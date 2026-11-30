"""Game Presets
All game configuration values should be defined here."""

STARTING_MONEY = 50000
MARKETPLACE_YEARS_VISIBLE = 40
# Base fee to buy an unowned line; fee increases over time via marketplace inflation
UNOWNED_LINE_BASE_FEE = 500
MARKETPLACE_BULK_DISCOUNT_PERCENT = 0.25
MARKETPLACE_BULK_DISCOUNT_THRESHOLD = 10
MARKETPLACE_TARGET_TOTAL_ITEMS = 60
# Standalone marketplace railcars at start and replenishment base: num_players * factor
MARKETPLACE_RAILCARS_PER_PLAYER_FACTOR = 4
# Starting marketplace quantity multipliers (applied after even distribution among types)
MARKETPLACE_LOCOMOTIVE_QUANTITY_FACTOR = 0.5
MARKETPLACE_NON_LOCOMOTIVE_VEHICLE_QUANTITY_FACTOR = 2.0
# Worker supplies at game start: base per player * this factor (see initialize_marketplace_trainsets)
MARKETPLACE_STARTING_WORKER_SUPPLY_FACTOR = 2.0
# Replenishment target scales with year (e.g. 1.0 at 1830, MARKETPLACE_TARGET_MAX_MULTIPLIER at 2050)
MARKETPLACE_REPLENISHMENT_START_YEAR = 1830
MARKETPLACE_REPLENISHMENT_END_YEAR = 2050
MARKETPLACE_TARGET_MAX_MULTIPLIER = 2.0
# Locomotive replenishment starts slow and increases over time (like railcars)
# At 1830: LOCOMOTIVE_REPLENISHMENT_START, at 2050: 1.0
# Early-game locomotive restock probability scales from this (1830) to 1.0 (2050).
MARKETPLACE_LOCOMOTIVE_REPLENISHMENT_START = 0.05
# Guaranteed standalone copies when a vehicle type is first invented
MARKETPLACE_NEW_LOCOMOTIVE_COPIES = 1  # legacy floor for locomotives (halved from 3)
MARKETPLACE_NEW_VEHICLE_COPIES_PER_PLAYER = 2  # min copies = num_players * this (doubled from 1)
# Through this calendar year, only this fraction of replenishment shortfall is filled per turn.
MARKETPLACE_EARLY_REPLENISHMENT_END_YEAR = 1845
MARKETPLACE_EARLY_REPLENISHMENT_FACTOR = 0.35
# Railcars restock faster than other vehicles: the standalone railcar stock the marketplace keeps
# is this much larger, and each turn fills this much more of the early-game shortfall (capped at all of it).
MARKETPLACE_RAILCAR_REPLENISHMENT_MULTIPLIER = 2.0
# Line construction speed: 2.0 = lines build in half the time (expedited)
LINE_BUILD_SPEED_MULTIPLIER = 2.0
# Batch consecutive segments into one build-queue job (fewer turns, same progressive map display).
LINE_BUILD_SEGMENT_BATCH_SIZE = 16
LINE_BUILD_SEGMENT_BATCH_MAX_LENGTH_GRID = 3.0

# NIMBY lawsuit when a player queues a new line (after NIMBYs activate in 1890).
# Chance is multiplied by elevation (underground 0.4 = 60% lower, above_ground 0.8 = 20% lower).
LINE_NIMBY_LAWSUIT_BASE_CHANCE = 0.10
LINE_NIMBY_ELEVATION_CHANCE_MULTIPLIER = {
    'underground': 0.4,
    'above_ground': 0.8,
    'street': 1.0,
    'water': 1.0,
}

# Government supplemental laws (beyond annual slate) and persistent news log size.
GOVERNMENT_RANDOM_LAW_FAVORABLE_CHANCE = 0.55
GOVERNMENT_RANDOM_LAW_UNFAVORABLE_CHANCE = 0.55
GOVERNMENT_RANDOM_LAW_EXTRA_FAVORABLE_CHANCE = 0.40
GOVERNMENT_RANDOM_LAW_EXTRA_UNFAVORABLE_CHANCE = 0.40
NEWS_LOG_MAX_ENTRIES = 120

# --- AI players (canonical strings for focus/difficulty; used by operations, ai, ai_training) ---
AI_FOCUSES = ('lobbying', 'marketplace', 'line_expansion', 'balanced')
AI_DIFFICULTIES = ('easy', 'medium', 'hard')
AI_DEFAULT_FOCUS = 'balanced'
AI_DEFAULT_DIFFICULTY = 'hard'
# First N year-end settlements may run negative annual net while bootstrapping; after that every year must net positive.
AI_BOOTSTRAP_TURNS = 5
# Calendar years from map/timeline start: looser payback / reserve heuristics so AIs can bootstrap like humans.
AI_EARLY_GROWTH_YEARS = 25
# During early growth, require est. annual profit * this >= build cost (vs 10 years after).
AI_EARLY_PAYBACK_YEARS = 16
# After bootstrap, new lines/extensions must pay back within this many years (stricter than early growth).
AI_SUSTAINED_PROFIT_PAYBACK_YEARS = 6
# Standard-map benchmark: AI vs human who takes no actions (only pays upkeep/taxes on starting assets).
AI_OUTLAST_IDLE_STARTING_MONEY = 50000
AI_OUTLAST_IDLE_TRIALS = 5
AI_OUTLAST_IDLE_MIN_WINS = 2
# Stop before Public TA establishment (1930) on standard preset.
AI_OUTLAST_IDLE_MAX_CALENDAR_YEARS = 95
# Profitability profile: first positive annual net during turns [5, 15]; from turn 16 through 1900 mostly positive.
AI_PROFITABILITY_ONSET_MIN_TURN = 5
AI_PROFITABILITY_ONSET_MAX_TURN = 15
AI_PROFITABILITY_SUSTAIN_THROUGH_CALENDAR_YEAR = 1900
AI_PROFITABILITY_SUSTAIN_MIN_FRACTION = 0.65
AI_PROFITABILITY_TEST_TRIALS = 5
AI_PROFITABILITY_TEST_MIN_WINS = 4
# Benchmark: 1 human vs 2 hard + 1 medium AI; each AI should hold more cash than the human by turn 50.
AI_BEATS_HUMAN_MONEY_TURNS = 50
AI_BEATS_HUMAN_MONEY_TRIALS = 5
AI_BEATS_HUMAN_MONEY_MIN_WINS = 3
AI_BEATS_HUMAN_MONEY_HARD_COUNT = 2
AI_BEATS_HUMAN_MONEY_MEDIUM_COUNT = 1
# AI merger acceptance guard: if projected survival exceeds this many turns at current loss rate,
# AI auto-rejects merger offers even when otherwise desperate.
AI_MERGE_MIN_TURNS_TO_LIVE_FOR_ACCEPT = 10
# Calendar years since timeline start before AI runs any merge logic (proposals, doomed-merge, desperate merge).
AI_MERGE_MIN_YEARS_BEFORE_CONSIDER = 4
# Mergers involving at least one AI auto-fail while elapsed calendar years since start are strictly below this (first five years when start+0..4).
AI_MERGE_AUTO_FAIL_FIRST_N_YEARS = 5
AI_MERGE_HEALTHY_PROFIT_THRESHOLD_PCT = 25.0
AI_MERGE_REJECT_CHANCE_PCT = 90.0

# --- AI route geometry (grid units; ~1 unit ≈ 1 km) ---
# Straight land chords between interrupted street sections (water crossings and ferries exempt).
AI_MAX_STRAIGHT_STREET_CONNECTOR_M = 60.0
AI_MAX_STRAIGHT_LAND_SEGMENT_GRID = AI_MAX_STRAIGHT_STREET_CONNECTOR_M / 1000.0
AI_MAX_STRAIGHT_LAND_SEGMENT_MILES = AI_MAX_STRAIGHT_LAND_SEGMENT_GRID / 1.609344
# Bus off-street connectors between street segments (AI only).
AI_BUS_MAX_CONNECTOR_M = 2.0
AI_BUS_MAX_CONNECTOR_GRID = AI_BUS_MAX_CONNECTOR_M / 1000.0
AI_BUS_CONNECTOR_COST_MULTIPLIER = 5.0
# Bus routes must hug road centerlines; no point on a land segment may be >5m off-street.
BUS_STREET_MAX_OFF_DISTANCE_M = 5.0
BUS_STREET_MAX_DISTANCE_GRID = BUS_STREET_MAX_OFF_DISTANCE_M / 1000.0
BUS_STREET_MIN_SEGMENT_COVERAGE = 1.0
# Human bus routes: entire combined land length must stay on streets (not a segment-count rule).
BUS_STREET_MIN_ROUTE_FRACTION = 1.0
# AI rail: strictly more than this fraction of route length must lie on OSM street polylines.
AI_RAIL_MIN_STREET_POLYLINE_ROUTE_FRACTION = 0.5
# Land segments shorter than this do not count toward on-street / OSM polyline length totals.
AI_MIN_STREET_QUALIFYING_SEGMENT_M = 10.0
AI_MIN_STREET_QUALIFYING_SEGMENT_GRID = AI_MIN_STREET_QUALIFYING_SEGMENT_M / 1000.0
# AI rail: segment must lie on an OSM road polyline (not a chord between polylines).
AI_RAIL_OSM_POLYLINE_MAX_DISTANCE_GRID = 0.012
AI_RAIL_OSM_POLYLINE_MIN_SEGMENT_COVERAGE = 0.92
# AI routes must keep inter-street straight connectors below this share of total length.
AI_MAX_INTER_STREET_CONNECTOR_ROUTE_FRACTION = 0.5
# Minimum route length (grid units) so AI can place two endpoint stations.
AI_BUS_MIN_TWO_STATION_ROUTE_LENGTH_GRID = 0.35
AI_RAIL_MIN_TWO_STATION_ROUTE_LENGTH_GRID = 0.60
# Reject AI routes whose path length exceeds start–end distance by more than this (V-shaped foldbacks).
AI_MAX_ROUTE_DETOUR_RATIO = 1.55
# AI routes that turn at least this sharply at an interior vertex count as doubling back (< 90°).
AI_ROUTE_BACKTRACK_TURN_DEGREES = 80.0
# Prefer street-following routes unless streets would be at least this many times longer than a chord.
# AI street routing: straight chords on road presets are limited to short connectors (see ai.py).

# AI station/line names may reference a street only when within this distance (meters).
AI_STATION_STREET_NAME_MAX_DISTANCE_M = 10.0
AI_STATION_STREET_NAME_MAX_DISTANCE_GRID = AI_STATION_STREET_NAME_MAX_DISTANCE_M / 1000.0
# When a new stop is this close to a station on another line, reuse that station's name (transfer hub).
AI_STATION_TRANSFER_NAME_MAX_DISTANCE_M = 20.0
# Same owner + same name within this distance merges into one station (add line to existing stop).
STATION_MERGE_MAX_DISTANCE_M = 20.0
# Same player may reuse a station name when the existing stop with that name is within this distance (m).
STATION_DUPLICATE_NAME_MAX_DISTANCE_M = STATION_MERGE_MAX_DISTANCE_M
# Construction cost fraction when extending a same-name station within merge distance (vs full new stop).
STATION_MERGE_CONSTRUCTION_COST_FRACTION = 0.5
# Station construction cost in 1830 money (before inflation and the construction multiplier):
# a new stop, plus this much for each extra line it serves from the start. Half the original
# 500 / 250.
STATION_BASE_COST = 250
STATION_ADDITIONAL_LINE_COST = 125
# Expanding an existing station to one of your lines that passes within reach of it costs
# STATION_ADDITIONAL_LINE_COST x STATION_MERGE_CONSTRUCTION_COST_FRACTION. "Within reach" is the
# same distance at which a station counts as on a line's route (0.5 grid units).
STATION_LINE_EXPANSION_RANGE_GRID = 0.5
# AI lines must not come back to where they started: once a line is at least
# AI_LINE_RETURN_CHECK_MIN_LENGTH_GRID long, its two ends must be at least this share of its
# length apart (loops and U-turns back toward the start are refused).
AI_LINE_END_SEPARATION_MIN_SHARE = 0.3
AI_LINE_RETURN_CHECK_MIN_LENGTH_GRID = 1.0
# Annual line-maintenance savings per multi-line merged station hub (nominal; inflation applied in ops).
STATION_MERGE_MAINTENANCE_SAVINGS = 50
AI_LINE_NAME_MAX_DISTANCE_M = 10.0
# A line is named after a street only when that street's polyline covers at least this fraction of route length.
AI_LINE_NAME_MIN_ROUTE_FRACTION = 0.5

# AI build scoring: routes running close and parallel to existing lines earn less (grid ≈ km).
AI_PARALLEL_COMPETITION_DISTANCE_M = 150.0
AI_PARALLEL_COMPETITION_DISTANCE_GRID = AI_PARALLEL_COMPETITION_DISTANCE_M / 1000.0

# AI appetite for additional lines after the first is revenue-positive.
AI_SECOND_LINE_BUILD_CHANCE_MIN = 0.52
AI_SECOND_LINE_BUILD_CHANCE_MAX = 0.78
AI_SECOND_LINE_MIN_YEARS_STREET_MAP = 2
AI_SECOND_LINE_MIN_YEARS_DEFAULT = 5
AI_SECOND_LINE_MONEY_STREET_MAP_WITH_PROFIT = 12000
AI_SECOND_LINE_MONEY_DEFAULT_WITH_PROFIT = 15000

# AI line creation: scales random anchor count, pair shuffle band, and stochastic build attempts.
AI_LINE_CREATION_RANDOMNESS_FACTOR = 1.75
AI_ROUTE_CANDIDATE_COUNT_DEFAULT = 8

# Small annual operating cost per train-hour of scheduled service (nominal; inflation applied in calc_maitnance).
SCHEDULE_OPERATING_COST_PER_TRAIN_HOUR = 0.004
# AI schedule budgeting: each train run costs this many train-hours of operating cost (conservative vs nominal hourly rate).
AI_SCHEDULE_COST_PER_RUN_MULTIPLIER = 8.0

# Applied to all construction costs (line creation, extension, stations, upgrades, ferries).
CONSTRUCTION_COST_MULTIPLIER = 2.0
# Loans (loans.py): base yearly interest (set per game in Game Settings), plus up to
# LOAN_MAX_RISK_PREMIUM for borrowers unlikely to repay. Repaid in equal instalments over a
# term the borrower picks (LOAN_MIN_TERM_YEARS-LOAN_MAX_TERM_YEARS); each year past the minimum
# adds LOAN_TERM_PREMIUM_PER_YEAR to the rate. Assets are seized after LOAN_SEIZURE_DEBT_YEARS
# year ends in debt.
# A new loan's rate: this (very low) base rate for a borrower sure to repay, plus up to
# LOAN_MAX_RISK_PREMIUM the less likely repayment is. Set once when the loan is taken.
LOAN_BASE_INTEREST_RATE = 0.01  # (was 2%)
LOAN_MAX_RISK_PREMIUM = 0.25
# Every new loan's whole rate (base + risk + term premiums) is multiplied by this (halved).
LOAN_INTEREST_MULTIPLIER = 0.5
LOAN_MIN_TERM_YEARS = 20
LOAN_MAX_TERM_YEARS = 40
LOAN_TERM_YEARS = LOAN_MIN_TERM_YEARS  # default term
LOAN_TERM_PREMIUM_PER_YEAR = 0.001
# AI companies borrow to keep about this much cash (1830 money) when the lender thinks they are
# likely enough to repay, and pay loans off early once they hold several times that.
AI_LOAN_TARGET_CASH = 15000
# An AI company whose cash would last fewer years than this at last year's loss borrows to cover
# that many years, accepting offers down to AI_LOAN_DISTRESS_MIN_REPAYMENT_CHANCE.
AI_LOAN_DISTRESS_RUNWAY_YEARS = 2
AI_LOAN_DISTRESS_MIN_REPAYMENT_CHANCE = 0.15
# Below this much cash (1830 money) an AI company counts as almost broke and borrows.
AI_LOAN_ALMOST_BROKE_CASH = 5000
# Help for AI companies that lost money last year: grants and lenders' repayment estimates are
# this much more favourable (more for bigger losses relative to costs).
LOSING_AI_AID_BOOST_MIN = 1.2
LOSING_AI_AID_BOOST_MAX = 1.4
# Yearly chance that a company the government does not favour still gets its grant.
# Government grants (transit subsidies, relief grants, government funding) are this much larger.
GRANT_SIZE_MULTIPLIER = 1.5
GOVERNMENT_RELIEF_GRANT_CHANCE = 0.25
# In the game's first EARLY_GRANT_YEARS years that chance is this many times higher.
EARLY_GRANT_CHANCE_MULTIPLIER = 3.0
EARLY_GRANT_YEARS = 5
# AI companies with idle cash expand quickly: above this reserve (1830 money) they try one extra
# line per AI_CASH_EXPANSION_MONEY_PER_LINE each turn, up to the per-turn maximum.
AI_CASH_EXPANSION_RESERVE = 30000
AI_CASH_EXPANSION_MONEY_PER_LINE = 15000
AI_CASH_EXPANSION_MAX_LINES_PER_TURN = 10
# The cash expansion (and help for full lines) gets its own time on top of the normal turn: a line
# search on a large street map can take a minute, so it would otherwise never run. Seconds per
# extra line it may open, and the most extra time one turn can take.
AI_CASH_EXPANSION_SECONDS_PER_LINE = 20.0
AI_CASH_EXPANSION_MAX_EXTRA_SECONDS = 100.0
# AI searches for new lines and extensions stop once they have found enough, instead of running
# until the turn clock is out: this many good new lines/extensions a turn (plus the extra lines
# a cash-rich company may open), a line search given up after this many misses in a row, and
# each line's extension search done at most this many times a turn when it finds nothing.
AI_SEARCH_ENOUGH_GOOD_BUILDS = 2
# Every AI company keeps a few lawyers (to fight lawsuits), whatever its focus, once it makes
# money: {years since the game started: lawyers}. Lobbying-focused companies keep more.
AI_BASE_LAWYERS_BY_YEARS = {5: 1, 20: 2}
AI_SEARCH_MAX_FAILED_LINE_SEARCHES = 2
AI_SEARCH_MAX_FAILED_EXTENSIONS_PER_LINE = 1
# During the cash expansion a new line only has to pay back its cost within this many years.
AI_CASH_EXPANSION_PAYBACK_YEARS = 40
# Government favour leans away from the company that is winning: at elections a seat changing
# hands goes to the leader with this weight at full dominance (1.0 = no change), and its
# favourable seats are kept less often (retention reduced by up to this much).
GOVERNMENT_WINNER_SEAT_WEIGHT_MIN = 0.5
GOVERNMENT_WINNER_RETENTION_PENALTY = 0.3
# Natural disasters pick lines and stations of the richer half of the companies this much more
# often (1.25 = 25% more likely).
DISASTER_TOP_HALF_TARGET_WEIGHT = 1.25
# Each maintenance worker on a line makes a disaster this much less likely to hit it (multiplied
# per worker), never below DISASTER_MAINTENANCE_MIN_FACTOR of the usual chance.
DISASTER_MAINTENANCE_WORKER_REDUCTION = 0.15
DISASTER_MAINTENANCE_MIN_FACTOR = 0.25
# No natural disaster in a game's first this many years (the first comes at random after that).
FIRST_DISASTER_EARLIEST_YEARS = 10
# Government-penalty lobbying: the fine on each target is at most this many times what the
# lobbying company paid (and at most the government's yearly funding), and never more than
# this share of the target's money when it is charged.
GOV_ATTACK_PENALTY_PER_LOBBY_DOLLAR = 2.0
GOV_ATTACK_MAX_SHARE_OF_MONEY = 0.25
# AIs gang up on a company that is winning: it is picked as the target of lawsuits and attack
# lobbying up to this many times as often (at full dominance), and rivals sue and attack up to
# AI_SUE_LEADER_MAX_BOOST times as often.
AI_TARGET_LEADER_MAX_WEIGHT = 4.0
AI_SUE_LEADER_MAX_BOOST = 2.5
AI_LOAN_MIN_REPAYMENT_CHANCE = 0.5
AI_LOAN_REPAY_CASH_MULTIPLE = 3
LOAN_MIN_AMOUNT = 1000
# Every company (until its assets are seized) can borrow at least this much, in 1830 money; more
# up to LOAN_NET_YEARS years of its yearly net plus half its fleet's value and its lines.
LOAN_BASE_CREDIT = 40000
LOAN_NET_YEARS = 8
LOAN_SEIZURE_DEBT_YEARS = 3
# Yearly line maintenance (upkeep) is this share of the line's base cost.
LINE_MAINTENANCE_COST_MULTIPLIER = 4.55625  # 4.0 cut to 3/4, halved twice, x4, x2, 3/4 twice, halved, x2, x1.5, then x0.9
# Building a line or extension costs this many times the base construction cost.
LINE_CONSTRUCTION_COST_MULTIPLIER = 1.575  # +40%, x1.5, then 3/4
# New vehicles cost this many times their catalog base price (vehicle_presets).
VEHICLE_PRICE_MULTIPLIER = 1.125  # x1.5, then 3/4
# Yearly trainset maintenance is the vehicles' own maintenance cost times this (tripled, halved,
# doubled, 3/4 twice, halved, doubled, x1.5, then x0.9).
VEHICLE_MAINTENANCE_COST_MULTIPLIER = 2.278125
# Rider counts shown to players are the simulated riders times this (1: shown as simulated, with
# no extra scaling).
RIDERSHIP_DISPLAY_MULTIPLIER = 1
# Poll and property taxes rise with inflation and, on top of that, this much more each year
# (compounded from the start of the timeline).
TAX_EXTRA_GROWTH_PER_YEAR = 0.005
# Poll and property taxes are this many times their base rates (tripled, 3/4, then x1.5).
TAX_MULTIPLIER = 3.375
# Income tax: a share of the year's line profit (positive profit only), before the National
# Congress's tax multipliers, laws and lobbying. INCOME_TAX_START_RATE at first; from the
# timeline's start + INCOME_TAX_RISE_DELAY_YEARS it rises INCOME_TAX_RISE_PER_YEAR every year
# up to INCOME_TAX_MAX_RATE (0% in 1830-1831, 3% in 1832, 6% in 1833 ... 60% from 1851).
INCOME_TAX_START_RATE = 0.0
INCOME_TAX_RISE_PER_YEAR = 0.03
INCOME_TAX_RISE_DELAY_YEARS = 2
INCOME_TAX_MAX_RATE = 0.60
# Track over land costs less where few people live: at least this share of the normal price
# in empty country, rising to full price at the map's busiest places (the top
# TRACK_COST_FULL_PRICE_TOP_FRACTION of populated cells).
TRACK_COST_MIN_POPULATION_FACTOR = 0.5
TRACK_COST_FULL_PRICE_TOP_FRACTION = 0.10
# Ferry route cost per grid unit of length (before the line-cost and construction multipliers).
# One fifth of the original 32 (40 x 0.8): ferries need no track, only landings.
FERRY_LENGTH_COST_PER_UNIT = 32.0 / 5

# Schedule / traversal physics (hours added per station stop; terminal turnaround per round trip).
STATION_DWELL_MINUTES_PER_STOP = 0.5
TERMINAL_TURNAROUND_MINUTES = 4.0
# Each busway carries up to this many buses/hour (rail lines have no track limit: trains pass).
TRACK_CAPACITY_TRAINS_PER_HOUR_BASE = 30.0
# Minimum schedule frequency step (0.25/hr = one train every 4 hours).
SCHEDULE_FREQUENCY_STEP = 0.25

# Share of the calendar year each timetable period represents (must sum to 1.0).
HOURS_PER_YEAR = 8760
SCHEDULE_PERIODS = ('peak', 'off_peak', 'night')
SCHEDULE_PERIOD_YEAR_FRACTIONS = {
    'peak': 0.4,
    'off_peak': 0.4,
    'night': 0.2,
}


# Riders per hour in each timetable period, relative to night: off-peak 6x, peak 24x (weekdays).
# Weekends have no peak: their hours are night and off-peak, at night 1 : off-peak 5.
# A period's hours a day come from SCHEDULE_PERIOD_YEAR_FRACTIONS (24 h x its fraction); on
# weekends the night keeps its hours and the rest of the day is off-peak.
RIDERSHIP_HOURLY_RATIOS = {
    'peak': 24.0,
    'off_peak': 6.0,
    'night': 1.0,
}
WEEKEND_HOURLY_RATIOS = {
    'off_peak': 5.0,
    'night': 1.0,
}
WEEKDAYS_PER_YEAR = 261
WEEKEND_DAYS_PER_YEAR = 104
# Before the Worker Protection Act there are no weekends: all 365 days are workdays.
WORKER_PROTECTION_ACT_YEAR = 1925


def workdays_per_year(year: int = None) -> tuple:
    """(workdays, weekend days) in ``year``: 365 and 0 before the Worker Protection Act, then
    WEEKDAYS_PER_YEAR and WEEKEND_DAYS_PER_YEAR (also when ``year`` is None)."""
    if year is not None and int(year) < WORKER_PROTECTION_ACT_YEAR:
        return 365, 0
    return WEEKDAYS_PER_YEAR, WEEKEND_DAYS_PER_YEAR
# Each traveller (TRIP_MAKING_SHARE_BY_YEAR of the population) makes this many trips a weekday,
# spread over the day by the hourly ratios; weekends follow at their own (lower) rate.
TRIPS_PER_TRAVELER_PER_WEEKDAY = 1.0


def period_hours_per_day(period: str, weekend: bool = False) -> float:
    """Hours a day of a timetable period (weekends: night as on weekdays, the rest off-peak)."""
    night = 24.0 * SCHEDULE_PERIOD_YEAR_FRACTIONS['night']
    if weekend:
        return {'night': night, 'off_peak': 24.0 - night}.get(period, 0.0)
    return 24.0 * SCHEDULE_PERIOD_YEAR_FRACTIONS[period]


def annual_trips_by_period(weekday_travelers: float, year: int = None) -> dict:
    """Trips a year in each timetable period: a weekday's trips (``weekday_travelers`` x
    TRIPS_PER_TRAVELER_PER_WEEKDAY) are spread over its hours by RIDERSHIP_HOURLY_RATIOS, giving
    each period's trips per hour; times its hours a day and the year's workdays, plus its weekend
    days at WEEKEND_HOURLY_RATIOS (the same night rate): workdays_per_year(year)."""
    workdays, weekend_days = workdays_per_year(year)
    daily = float(weekday_travelers) * float(TRIPS_PER_TRAVELER_PER_WEEKDAY)
    unit_hours = sum(RIDERSHIP_HOURLY_RATIOS[p] * period_hours_per_day(p) for p in SCHEDULE_PERIODS)
    per_hour = daily / unit_hours if unit_hours > 0 else 0.0   # trips in a night hour
    out = {}
    for p in SCHEDULE_PERIODS:
        weekday = per_hour * RIDERSHIP_HOURLY_RATIOS[p] * period_hours_per_day(p) * workdays
        weekend = (per_hour * WEEKEND_HOURLY_RATIOS.get(p, 0.0) * period_hours_per_day(p, weekend=True)
                   * weekend_days)
        out[p] = weekday + weekend
    return out


def annual_trips_per_traveler(year: int = None) -> float:
    """Trips a year each traveller makes (365 before the Worker Protection Act; then about 297:
    every weekday, plus quieter weekends)."""
    return sum(annual_trips_by_period(1.0, year).values())


# Capacity is checked only against the year's peak: the riders who travel at peak, each counted
# this many times, must fit in the peak trips (peak trips x seats per trip). Off-peak and night
# never limit riders.
RIDERSHIP_CAPACITY_RIDER_MULTIPLIER = 3.0
CAPACITY_PERIOD = 'peak'


# Riders on longer lines accept higher fares: up to LONG_DISTANCE_FARE_MAX_MULTIPLIER times the
# year's fare cap on a line of LONG_DISTANCE_FARE_FULL_MILES or more, rising evenly from 1x at
# LONG_DISTANCE_FARE_START_MILES.
LONG_DISTANCE_FARE_MAX_MULTIPLIER = 5.0
LONG_DISTANCE_FARE_START_MILES = 3.0
LONG_DISTANCE_FARE_FULL_MILES = 20.0


def long_distance_fare_multiplier(route_miles: float) -> float:
    """How many times the year's fare cap riders accept on a line this long (1x to 5x)."""
    miles = float(route_miles or 0.0)
    span = max(1e-6, LONG_DISTANCE_FARE_FULL_MILES - LONG_DISTANCE_FARE_START_MILES)
    share = max(0.0, min(1.0, (miles - LONG_DISTANCE_FARE_START_MILES) / span))
    return 1.0 + (LONG_DISTANCE_FARE_MAX_MULTIPLIER - 1.0) * share


# Riders care how often trains come. The share of possible riders who take a line is
# multiplied by frequency_ridership_factor(trains/hour in the period they travel): nobody rides a
# line in a period it does not run, RIDERSHIP_FREQUENCY_MIN_FACTOR with very rare service, rising
# evenly to 1.0 at RIDERSHIP_FREQUENCY_FULL_TPH (a train every 10 minutes) or more.
RIDERSHIP_FREQUENCY_FULL_TPH = 6.0
RIDERSHIP_FREQUENCY_MIN_FACTOR = 0.4


def frequency_ridership_factor(peak_trains_per_hour: float) -> float:
    """Share of a line's possible riders who wait for it, from its trains/hour in that period:
    0 with no service, 0.4 with very rare service, up to 1."""
    tph = max(0.0, float(peak_trains_per_hour or 0.0))
    if tph <= 0.0:
        return 0.0
    return RIDERSHIP_FREQUENCY_MIN_FACTOR + (1.0 - RIDERSHIP_FREQUENCY_MIN_FACTOR) * min(1.0, tph / RIDERSHIP_FREQUENCY_FULL_TPH)


def ridership_period_share(period: str, year: int = None) -> float:
    """Share of the year's riders who travel in ``period`` (annual_trips_by_period)."""
    trips = annual_trips_by_period(1.0, year)
    total = sum(trips.values())
    return trips.get(period, 0.0) / total if total > 0 else 0.0


def schedule_frequency_factor(schedule: dict, year: int = None) -> float:
    """Share of a line's possible riders who take it over the year: in each period
    (peak, off-peak, night) riders are more likely to ride the more often the line comes then
    (frequency_ridership_factor of that period's trains/hour), weighted by how many riders
    travel in each period (ridership_period_share)."""
    sched = schedule or {}
    total = weight = 0.0
    for period in SCHEDULE_PERIODS:
        w = ridership_period_share(period, year)
        total += w * frequency_ridership_factor(sched.get(period, 0))
        weight += w
    return total / weight if weight > 0 else frequency_ridership_factor(0)


def schedule_weighted_trips_per_hour(schedule: dict) -> float:
    """Blended trips/hour from peak/off-peak/night weighted by year fraction."""
    sched = schedule or {}
    return sum(
        float(sched.get(period, 0) or 0) * SCHEDULE_PERIOD_YEAR_FRACTIONS[period]
        for period in SCHEDULE_PERIODS
    )


# Schedules (trains/hour) are kept to the nearest hundredth; the smallest service above none.
SCHEDULE_FREQUENCY_DECIMALS = 2
SCHEDULE_MIN_NONZERO_FREQUENCY = 0.2


def round_schedule_frequency(frequency: float) -> float:
    """A trains/hour figure to the nearest hundredth (maximums and schedules alike)."""
    return round(max(0.0, float(frequency or 0)), SCHEDULE_FREQUENCY_DECIMALS)


def normalize_schedule_frequency(frequency: float, max_frequency: float = None) -> float:
    """A schedule as stored: within the line's maximum, to the nearest hundredth, and either 0
    or at least SCHEDULE_MIN_NONZERO_FREQUENCY (closer to 0 than to the minimum: 0). A line that
    cannot reach the minimum at all (its maximum is lower) may run at its maximum."""
    freq = max(0.0, float(frequency or 0))
    cap = None if max_frequency is None else round_schedule_frequency(max_frequency)
    if cap is not None:
        freq = min(freq, cap)
    freq = round_schedule_frequency(freq)
    if 0.0 < freq < SCHEDULE_MIN_NONZERO_FREQUENCY:
        if freq < SCHEDULE_MIN_NONZERO_FREQUENCY / 2.0:
            return 0.0
        if cap is not None and cap < SCHEDULE_MIN_NONZERO_FREQUENCY:
            return cap
        return SCHEDULE_MIN_NONZERO_FREQUENCY
    return freq


def format_schedule_frequency(frequency: float) -> str:
    """Human-readable schedule rate: 2/hr, or 1 every 2 hrs when below 1/hr."""
    freq = max(0.0, float(frequency or 0))
    if freq <= 0:
        return "0/hr"
    freq = round_schedule_frequency(freq)
    if freq <= 0:
        return "0/hr"
    if freq >= 1.0:
        if abs(freq - round(freq)) < 1e-9:
            return f"{int(round(freq))}/hr"
        return f"{freq:.2f}".rstrip('0').rstrip('.') + "/hr"
    interval_hours = 1.0 / freq
    if abs(interval_hours - round(interval_hours)) < 1e-9:
        n = int(round(interval_hours))
        suffix = "hr" if n == 1 else "hrs"
        return f"1 every {n} {suffix}"
    return f"{freq:.2f}".rstrip('0').rstrip('.') + "/hr"

# --- Rail / bus route geometry (grid units; ~1 unit ≈ 1 km on standard maps) ---
# Maximum heading change at a vertex (degrees). Blocks U-turns and hairpins on rail lines.
MAX_TRAIN_ROUTE_TURN_DEGREES = 105
MAX_BUS_ROUTE_TURN_DEGREES = 145
# Minimum approximate turn radius for rail (meters-scale when 1 grid unit ≈ 1 km).
MIN_TRAIN_TURN_RADIUS_GRID = 0.035
# Ignore OSM micro-vertices shorter than this when checking turn angle / radius.
ROUTE_TURN_CHECK_MIN_SEGMENT_GRID = 0.025

# Stations placed in water must be within this distance of land (meters).
STATION_MAX_DISTANCE_FROM_LAND_M = 60.0
# Ferry routes and terminals may be on land but must stay within this distance of water (meters).
FERRY_MAX_DISTANCE_FROM_WATER_M = 100.0

MAJOR_TERMINAL_STATION_NAMES = (
    "Union Station",
    "Central Station",
    "Grand Terminal",
    "City Terminal",
    "Metropolitan Terminal",
    "Main Terminal",
    "Civic Center Station",
    "Terminal Station",
    "Exchange Station",
)
MAJOR_TERMINAL_STATION_INTERVAL = 50


def pick_major_terminal_station_name(seed_mix: int, existing_names: set) -> str | None:
    """Return an unused major-terminal name ~1/MAJOR_TERMINAL_STATION_INTERVAL of the time."""
    if (int(seed_mix) % MAJOR_TERMINAL_STATION_INTERVAL) != 0:
        return None
    import random
    rng = random.Random(int(seed_mix) & 0xFFFFFFFF)
    pool = list(MAJOR_TERMINAL_STATION_NAMES)
    rng.shuffle(pool)
    for base in pool:
        if base not in existing_names:
            return base
    for base in pool:
        for dis in (" North", " South", " East", " West", " Central"):
            cand = f"{base}{dis}"
            if cand not in existing_names:
                return cand
    return None

# Construction cost multiplier for segments that do not follow streets (endpoints + midpoint).
OFF_STREET_SEGMENT_COST_MULTIPLIER = 2.5
# Off-street segments at or below this grid length (0.02 = 20 m) incur no build penalty, NIMBY boost, or maintenance surcharge.
AI_OFF_STREET_FREE_SEGMENT_GRID = 0.02
# NIMBY lawsuit chance scales with off-street share: chance *= (1 + fraction * bonus).
OFF_STREET_NIMBY_CHANCE_BONUS_PER_FRACTION = 2.0
# Line maintenance scales with off-street share: cost *= (1 + fraction * bonus).
OFF_STREET_MAINTENANCE_COST_BONUS_PER_FRACTION = 1.0
# Bus and ferry lines pay no line (track) upkeep: buses use public streets and boats use open
# water. A bus line pays only for its off-street stretches, at the railroad rate. Their vehicles
# are charged their own maintenance, and each stop or terminal a yearly upkeep (before
# inflation): bus stops are cheap, ferry terminals (piers) expensive.
BUS_STOP_MAINTENANCE_PER_YEAR = 10
FERRY_TERMINAL_MAINTENANCE_PER_YEAR = 400

# --- War (random world events; configurable in Game settings) ---
# Per-year probabilities after advancing the calendar (each End Year).
WAR_START_CHANCE_PER_YEAR = 0.02
WAR_END_CHANCE_PER_YEAR = 0.30
WAR_WORKER_DRAFT_CHANCE_PER_YEAR = 0.50
# Multiplier applied to marketplace worker hire cost while a war is active (new hires / expanded crews).
WAR_NEW_WORKER_COST_MULTIPLIER = 1.25

# Pacifism law (draft + committee): multiplies per-year war *start* chance for this many
# consecutive "enter calendar year" war rolls (first roll is when advancing into passage_year + 1).
PACIFISM_WAR_START_CHANCE_MULTIPLIER = 0.5
PACIFISM_DURATION_CALENDAR_YEARS = 10

# --- News article pools (defaults; custom rulesets override via news.json) ---
# Economy/history style blurbs used when a year is otherwise quiet.
NEWS_ECONOMY_ARTICLES = (
    (
        "Commuter Briefing: Demand Concentrates in Dense Districts",
        "Early counts show stronger ridership on high-population trunk links and weaker performance on fringe corridors.",
    ),
    (
        "Labor Desk: Skilled Transit Hiring Tightens",
        "Operators reported rising competition for engineers and maintenance staff as networks scale service.",
    ),
    (
        "City Desk: Transit-Oriented Growth Accelerates",
        "Developers cited station access as a key driver behind new residential and commercial projects.",
    ),
    (
        "Regional Snapshot: Inner-City Corridors Outperform Suburban Loops",
        "Analysts noted that short headways and dense stop spacing continue to favor central corridors.",
    ),
    (
        "Finance Watch: Operators Prioritize Cash-Positive Routes",
        "Boards are delaying prestige expansions in favor of links that recover construction costs faster.",
    ),
    (
        "Planning Desk: Station Upgrades Beat Long Detours",
        "Agencies reported better returns from station infill than from low-demand edge extensions.",
    ),
    (
        "Transit Brief: Weekend Ridership Climbs With Waterfront Events",
        "Event-driven demand gave several mixed-use districts their busiest non-workday since records began.",
    ),
    (
        "Economic Pulse: Freight Spurs Off-Peak Passenger Growth",
        "Shared corridor investments unexpectedly improved late-evening passenger reliability.",
    ),
    (
        "Metro Outlook: Faster Construction Timelines Shift Competitive Balance",
        "Firms that finish lines quickly are reaching stable cash flow ahead of rivals.",
    ),
    (
        "Market Minute: Vehicle Debuts Trigger Fleet Modernization",
        "Older rolling stock is being retired sooner as operators chase maintenance savings.",
    ),
    (
        "Urban Desk: Dense Borough Connectors Capture New Riders",
        "Cross-neighborhood links posted stronger adoption than long peripheral branches.",
    ),
    (
        "Operations Column: Timetable Discipline Improves Reliability",
        "Dispatch managers credited tighter peak schedules for fewer cascading delays.",
    ),
    (
        "Steel Desk: Bridge Rivets in Short Supply After Canal Boom",
        "Contractors warned that delayed deliveries could push elevated extensions into next season.",
    ),
    (
        "Harbor Report: Ferry Links Steal Riders From Peripheral Rail Spurs",
        "Analysts said water crossings remained cheaper to build than long inland detours.",
    ),
    (
        "Winter Ledger: Coal Contracts Lift Operating Costs for Steam Operators",
        "Several firms paused nonessential maintenance until fuel quotes stabilized.",
    ),
    (
        "Bond Desk: Municipal Notes Fund Two Elevated Spines",
        "Investors accepted modest yields after agencies pledged transparent ridership audits.",
    ),
    (
        "Workforce Column: Apprentice Programs Ease Engineer Shortage",
        "Graduates reportedly learned signaling faster when taught beside active yards.",
    ),
    (
        "Freight Brief: Shared Tracks Raise Nighttime Passenger Delays",
        "Dispatchers asked shippers for tighter windows after commuters filed formal complaints.",
    ),
    (
        "Retail Survey: Kiosks Near Gates Outsell Suburban Park-and-Rides",
        "Merchants credited foot traffic from timed transfer bonuses.",
    ),
    (
        "Capital Markets: Smaller Operators Tap Private Rail Loans",
        "Analysts warned covenant clauses could bite if ridership missed spring targets.",
    ),
)

# Capitol, city hall, and boardroom filler when event-driven politics is quiet.
NEWS_POLITICS_ARTICLES = (
    (
        "Committee Chair Demands 'Moral Velocity' on Every New Line",
        "Lobbyists promised faster approvals if operators agreed to publish weekly virtue bulletins.",
    ),
    (
        "Opposition Bloc Files Motion to Rename Rush Hour 'Patriotic Mobility Hour'",
        "Debate stalled when clerks could not find enough ink for revised timetables.",
    ),
    (
        "National Congress Schedules Emergency Hearing on Hat Rules in First Class",
        "Witnesses testified that improper millinery caused measurable platform congestion.",
    ),
    (
        "Mayoral Aide Leaks Plan to Tax Whistles by Decibel",
        "Engineers called the proposal unworkable and requested an exemption for fog.",
    ),
    (
        "Senator Pledges Underground Network 'Visible From the Moon, Eventually'",
        "Cartographers noted the moon has not yet commented on the feasibility study.",
    ),
    (
        "City Council Split on Whether Pigeons Count as Stakeholders",
        "Legal counsel advised feeding pigeons does not constitute formal consultation.",
    ),
    (
        "Governor Signs Bill Requiring Two Signatures Per Ticket Punch",
        "Clerks union celebrated job security; riders formed longer queues overnight.",
    ),
    (
        "Patronage Inquiry Targets Firms That Painted Stations the Wrong Blue",
        "Investigators said the shade was 'insufficiently loyal to municipal tradition.'",
    ),
    (
        "Reform Caucus Proposes Public Ownership of Lost Umbrellas",
        "Analysts predicted fierce debate once someone locates the central umbrella vault.",
    ),
    (
        "Election Rumor Mill: Incumbent Promises Free Timetables, Opponent Promises Accurate Ones",
        "Pollsters reported voters undecided between optimism and punctuality.",
    ),
    (
        "Foreign Envoy Tours Depot, Mistakes Coal Pile for Diplomatic Reception",
        "Protocol officers recovered gracefully by serving tea on a flatcar.",
    ),
    (
        "Budget Office Cuts Ribbon Budget, Increases Subpoena Budget",
        "Agency spokesmen called the rebalancing 'a mature prioritization of accountability.'",
    ),
    (
        "Zoning Board Approves Station Next to Brewery, Denies Station Next to Library",
        "Members cited 'acceptable ambient cheering' versus 'unhelpful silence.'",
    ),
    (
        "Whistleblower Alleges Favoritism in Assignment of Ceremonial Shovels",
        "The comptroller promised a transparent lottery for all future groundbreakings.",
    ),
    (
        "Opposition Demands Public Inquiry Into Ghost Platforms",
        "Witnesses swore they saw timetables listing stops that cartographers denied existed.",
    ),
    (
        "Coalition Proposes Mileage Tax on Every Wheel Turn",
        "Engineers asked whether odometers on locomotives count as wheels for accounting purposes.",
    ),
    (
        "Ethics Panel Reviews Free Coffee at Board Hearings",
        "Lobbyists argued the beverage was ceremonial and therefore constitutionally protected.",
    ),
)

# Odd/comedic flavor pieces (headline, body, min_year).
NEWS_ODDITIES_ARTICLES = (
    (
        "Nose Guild Protests New Ventilation Standard at Underground Stops",
        "Delegates argued that 'adequate airflow' insults centuries of nasal craftsmanship; commuters sneezed in solidarity.",
        0,
    ),
    (
        "City Awards Contract for Platform Nose-Warmers, Budget Office Baffled",
        "Vendors promised wool-lined nostril cozies for winter riders; medical advisers requested a pilot program first.",
        1885,
    ),
    (
        "Cuts on cheese factory made, possibly causing a sulfer smell.",
        "City officials denied transport links were to blame, but commuters reported an unforgettable morning rush.",
        0,
    ),
    (
        "Pigeon Union Demands Platform Seating Rights",
        "Negotiations continue after birds occupied three benches and delayed two ceremonial ribbon cuttings.",
        0,
    ),
    (
        "Transit Police Recover 200 Umbrellas From One Depot",
        "Management called it an 'inventory miracle' and promised a transparent lost-and-found reform plan.",
        0,
    ),
    (
        "Mayor Unveils Ribbon-Cutting Scissors the Size of a Railcar",
        "The event ran twenty minutes late after crews needed a flatbed to deliver the ceremonial equipment.",
        0,
    ),
    (
        "Conductors Report Ghost Stop That Exists Only on One Paper Map",
        "Passengers were reassured after officials confirmed no one can buy a ticket to nowhere.",
        0,
    ),
    (
        "Station Cat Promoted to Assistant Schedule Auditor",
        "After repeatedly sitting on late train reports, the feline was credited with spotlighting delays.",
        0,
    ),
    (
        "Rush-Hour Brass Band Mistaken for New Warning Signal",
        "Commuters applauded, then filed formal feedback requesting fewer trumpets before coffee.",
        0,
    ),
    (
        "Ticket Booth Introduces 'Mystery Fare' Jar, Finance Team Panics",
        "Auditors clarified the jar is decorative and not a replacement for standard accounting.",
        0,
    ),
    (
        "Engineers Win Debate Over Whether Tea Kettle Counts as Steam Tech",
        "The committee adjourned after a demonstration set off every alarm in the annex.",
        0,
    ),
    (
        "Prototype Seat Cushion Rated More Popular Than Destination",
        "Survey respondents praised comfort while admitting they forgot where they were going.",
        0,
    ),
    (
        "Announcer Accidentally Reads Lunch Order Instead of Delay Notice",
        "Passengers now know someone wants two soups and no onions at trackside.",
        0,
    ),
    (
        "Commuters Form Queue to Thank Escalator for Functioning Correctly",
        "Maintenance crews described the celebration as 'unexpected but morale-boosting.'",
        0,
    ),
    (
        "Station Clock Apologizes for Being Seven Minutes Dramatic",
        "Technicians say the mechanism was fine; the issue was an enthusiastic paint job.",
        0,
    ),
    (
        "Lost-and-Found Returns One Violin, Two Boots, and a Mayoral Sash",
        "Officials declined to explain why the sash was tagged as 'musical equipment.'",
        0,
    ),
    (
        "Transit Mascot Declares Tuesday as Officially 'Almost Friday'",
        "Productivity rose briefly before staff remembered calendars are legally binding.",
        0,
    ),
    (
        "Platform Chalk Artist Draws Faster Service, Riders Call It Manifesting",
        "Within hours, dispatch said the drawing had no causal impact, but thanked everyone anyway.",
        0,
    ),
    (
        "Depot Cafeteria Names Sandwich After Most Delayed Route",
        "Sales surged, mostly from staff stress-testing the concept during shift changes.",
        0,
    ),
    (
        "TV show product places tranclucent clothing",
        "Broadcast sponsors celebrated a record audience while censors quietly updated the rulebook overnight.",
        1927,
    ),
    (
        "Late-Night Radio Claims Tunnels Are Perfect for Echo-Based Weather Forecasts",
        "Meteorologists disagreed, but admitted the acoustics were excellent.",
        1900,
    ),
    (
        "Cinema Newsreel Credits Train Whistle for Dramatic Box Office Recovery",
        "Producers denied any sponsorship while handing out complimentary timetables.",
        1910,
    ),
    (
        "Experimental Neon Timetable Causes Three Poets to Miss Their Stops",
        "Cultural critics praised the lighting and requested a second viewing.",
        1920,
    ),
    (
        "Portable Camera Crew Films Entire Platform Arguing About Hat Etiquette",
        "Editors called it a breakthrough in unscripted urban storytelling.",
        1895,
    ),
    (
        "Department Store Installs Miniature Train in Window, Adults Queue First",
        "Retail analysts called the display 'a triumph of civic-themed impulse shopping.'",
        1880,
    ),
    (
        "Perfume Counter at Terminus Declared 'Too Powerful for Timetables'",
        "Dispatchers reported three conductors detoured by involuntary nostalgia.",
        1890,
    ),
    (
        "Street Vendor Sells 'Authentic Tunnel Echo' in Tin Cans",
        "Buyers insisted the product was immersive; acousticians called it beans.",
        1905,
    ),
    (
        "Newspaper Runs Poll: Should Conductors Tip Hats to Puddles?",
        "Results were inconclusive after rain canceled the follow-up survey.",
        1875,
    ),
    (
        "Orphaned Parasol Found Riding Solo to End of Line",
        "Attendants adopted it as mascot until finance asked for a fare.",
        1888,
    ),
    (
        "City Declares War on Loose Buttons, Declares Truce by Lunch",
        "Tailors union credited the peace accord to superior thread.",
        1900,
    ),
    (
        "Inspector General Finds Depot Clock Running on Enthusiasm",
        "Technicians replaced the spring and apologized to punctual commuters.",
        1885,
    ),
    (
        "Museum Offers Free Admission to Anyone Who Can Pronounce 'Intermodal'",
        "Winners received commemorative tokens redeemable at exactly one kiosk.",
        1925,
    ),
    (
        "Citizens Petition to Replace Turnstiles With Polite Applause",
        "Finance officials noted applause does not yet integrate with fare collection.",
        1898,
    ),
    (
        "Snowstorm Traps Brass Band Inside Waiting Room for Six Hours",
        "Passengers reported the impromptu concert improved morale if not departure times.",
        1870,
    ),
)

# Share prices (stocks.py). Price = company value / shares x economy index, where value is
# cash - debt + fleet value + yearly net x a multiple (a smaller multiple for losses).
STOCK_SHARES_OUTSTANDING = 10000
# A share never trades below a cent, even for a company worth nothing (or bankrupt).
STOCK_MIN_PRICE = 0.01
STOCK_EARNINGS_MULTIPLE = 10.0
STOCK_LOSS_MULTIPLE = 5.0
# Vehicles count at this share of what they cost new.
STOCK_FLEET_VALUE_SHARE = 0.5
# The economy index: the market cycle below x (1 + this x (last year's map population growth - 2%))
# x seeded market noise (log-normal with this spread).
ECONOMY_POPULATION_GROWTH_WEIGHT = 5.0
ECONOMY_NOISE = 0.05
# Long-run market cycle (1.0 = normal): booms above 1, financial panics and depressions below.
# Years not listed are 1.0.
ECONOMY_HISTORY = {
    1835: 1.10, 1836: 1.12, 1837: 0.75, 1838: 0.80, 1839: 0.85, 1840: 0.85, 1841: 0.88, 1842: 0.85,
    1852: 1.10, 1853: 1.10, 1857: 0.78, 1858: 0.85,
    1863: 1.10, 1864: 1.10, 1869: 0.90, 1871: 1.05, 1872: 1.08, 1873: 0.75, 1874: 0.80, 1875: 0.82,
    1876: 0.85, 1877: 0.88, 1878: 0.90,
    1881: 1.08, 1884: 0.88, 1890: 0.92, 1893: 0.75, 1894: 0.80, 1895: 0.88, 1896: 0.85,
    1899: 1.08, 1901: 0.92, 1906: 1.08, 1907: 0.78, 1908: 0.88, 1913: 0.92, 1914: 0.85,
    1919: 1.05, 1920: 0.85, 1921: 0.80, 1925: 1.10, 1926: 1.12, 1927: 1.18, 1928: 1.28, 1929: 0.85,
    1930: 0.70, 1931: 0.55, 1932: 0.45, 1933: 0.55, 1934: 0.60, 1935: 0.70, 1936: 0.80, 1937: 0.75,
    1938: 0.70, 1939: 0.80, 1940: 0.85, 1941: 0.90,
    1946: 0.95, 1950: 1.05, 1954: 1.08, 1955: 1.12, 1956: 1.10, 1958: 0.95, 1960: 0.95,
    1964: 1.10, 1965: 1.12, 1966: 1.05, 1969: 0.95, 1970: 0.90, 1973: 0.85, 1974: 0.70, 1975: 0.80,
    1979: 0.92, 1980: 0.90, 1981: 0.88, 1982: 0.85, 1987: 0.90, 1990: 0.92,
    1995: 1.10, 1996: 1.15, 1997: 1.20, 1998: 1.25, 1999: 1.30, 2000: 1.15, 2001: 0.90, 2002: 0.80,
    2007: 1.05, 2008: 0.65, 2009: 0.75, 2010: 0.90, 2020: 0.85, 2021: 1.10, 2022: 0.90,
}


# AI ferry companies run most ferry lines out of a main terminal (their first line's busiest end):
# this share of ferry builds tries routes starting within this distance of it first.
AI_FERRY_MAIN_TERMINAL_SHARE = 0.8
AI_FERRY_MAIN_TERMINAL_RADIUS_GRID = 1.5


# Lobbying an unaffiliated National Congress seat (no allegiance) takes this share of the money a
# seat held by another company needs for the same chance of success.
LOBBY_UNAFFILIATED_SEAT_POWER_FACTOR = 0.5


# Riders between two places split between their options (walking or driving, and each line
# route): an option's weight is (1 - gap / this)^2, gap = how much worse its score (time and
# fare) is than the best option's, as a share of the best's. 0.5: routes up to 50% worse still
# draw some riders (one 10% worse gets about 39% of them). 0: all riders take the best route.
RIDERSHIP_ROUTE_SPLIT_RANGE = 0.5


# Share of the population that commutes beyond an easy walk (one trip each weekday; see
# annual_trips_by_period), whole map (city and countryside), after big-city history:
# - 1830: the walking city; most workers lived within about half a mile of work, and a big city
#   had only about 100 omnibuses (plus the ferries) for its whole region.
# - 1860: about 43 transit rides a city resident a year, so a few percent of the region.
# - 1900: about 246 rides a city resident a year (horse cars, cable cars, elevated lines), the
#   region around the city far less.
# - 1930: the transit peak (over 400 rides a city resident a year in the 1920s).
# - 1960: workers about 36% of the population, about 1 in 6 walking or working at home; the rest
#   commute, by car or transit (cars compete with transit here).
# A smooth curve through these years; flat after the last.
TRIP_MAKING_SHARE_BY_YEAR = {
    1830: 0.015,
    1860: 0.04,
    1900: 0.10,
    1930: 0.20,
    1960: 0.30,
}


# Early game boost: from the timeline's start through EARLY_RIDES_LAST_YEAR every simulated trip
# counts this many times (riders and fares). 1.0: no boost (it was 2.0).
EARLY_RIDES_MULTIPLIER = 1.0
EARLY_RIDES_LAST_YEAR = 1850


def early_rides_multiplier(year: int) -> float:
    """How many times each simulated trip counts in ``year`` (EARLY_RIDES_MULTIPLIER through
    EARLY_RIDES_LAST_YEAR, then 1)."""
    return float(EARLY_RIDES_MULTIPLIER) if int(year) <= int(EARLY_RIDES_LAST_YEAR) else 1.0


def trip_making_share(year: int) -> float:
    """Share of the population that makes a trip in ``year``: a smooth curve through
    TRIP_MAKING_SHARE_BY_YEAR (monotone cubic: through every milestone, never overshooting
    between them), levelling off to flat after the last milestone."""
    years = sorted(TRIP_MAKING_SHARE_BY_YEAR)
    values = [float(TRIP_MAKING_SHARE_BY_YEAR[y]) for y in years]
    y = float(year)
    if y <= years[0]:
        return values[0]
    if y >= years[-1]:
        return values[-1]
    n = len(years)
    slopes = [(values[i + 1] - values[i]) / (years[i + 1] - years[i]) for i in range(n - 1)]
    # Tangents (Fritsch-Carlson): harmonic mean of neighbouring slopes inside, 0 at the last
    # milestone (the curve flattens into the level that follows), one-sided at the first.
    tangents = [0.0] * n
    tangents[0] = slopes[0]
    for i in range(1, n - 1):
        a, b = slopes[i - 1], slopes[i]
        if a * b <= 0:
            tangents[i] = 0.0
        else:
            w1 = 2 * (years[i + 1] - years[i]) + (years[i] - years[i - 1])
            w2 = (years[i + 1] - years[i]) + 2 * (years[i] - years[i - 1])
            tangents[i] = (w1 + w2) / (w1 / a + w2 / b)
    tangents[-1] = 0.0
    for i in range(n - 1):
        if years[i] <= y <= years[i + 1]:
            h = years[i + 1] - years[i]
            t = (y - years[i]) / h
            h00 = 2 * t ** 3 - 3 * t ** 2 + 1
            h10 = t ** 3 - 2 * t ** 2 + t
            h01 = -2 * t ** 3 + 3 * t ** 2
            h11 = t ** 3 - t ** 2
            return (h00 * values[i] + h10 * h * tangents[i]
                    + h01 * values[i + 1] + h11 * h * tangents[i + 1])
    return values[-1]


# AI extensions keep going the way the line was going: the target must lie within this many
# degrees of the line's heading, measured over its last AI_EXTENSION_DIRECTION_LOOKBACK_GRID.
AI_EXTENSION_MAX_TURN_DEGREES = 60.0
AI_EXTENSION_DIRECTION_LOOKBACK_GRID = 3.0


# AI line scoring ranks candidate pairs with a cheap population formula, then re-scores this many
# of the best with the trip matrix (the real ridership's), which decides among them.
AI_MATRIX_SHORTLIST = 5

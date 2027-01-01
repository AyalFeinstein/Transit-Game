"""Game Presets
All game configuration values should be defined here."""

# Every yearly cost (running, crew, upkeep of lines, stations and vehicles; workers' pay in worker.py)
# times this: cut on 28 December 2026, when the base fare began to rise along a compounding curve and
# riders on long and good lines stopped paying several times as much. Building and buying cost the same as before.
RECURRING_COST_LEVEL = 0.3
# Everything a line costs to maintain (its track, vehicles, stations, street crossings and track wear) is this many
# times that. (LINE_MAINTENANCE_COST_MULTIPLIER has it for trains, _bus_or_ferry_line_maintenance for buses and boats.)
LINE_UPKEEP_LEVEL = 0.95   # (cut 5% on 30 December 2026)
# ... and for a train line this many times that, by the level of its track. Each stretch of track counts at its own level,
# the rest of the line's maintenance at the average of its track (Line.level_upkeep_factor). (From 31 December 2026.)
LEVEL_UPKEEP_FACTOR = {'street': 0.375, 'ground': 0.375, 'above_ground': 1.0, 'underground': 2.0}   # (street and ground 0.5 at first)

import functools
STARTING_MONEY = 100000   # (100,000 on 20 December 2026) (50,000, doubled, cut to 70,000 on 13 December 2026, back to 50,000 the same day; 35,000 on 15 December 2026; 50,000 on 16 December 2026)
# A game set to have no end (the New Game setting) plays on past the timeline's end year; from
# then on the map's population falls by this share every year (and riders with it).
POST_END_POPULATION_DECLINE_PER_YEAR = 0.01
# Trainsets every company starts with (an AI company's suit its specialties).
STARTING_TRAINSETS = 2
# Each starting vehicle picked as a bus gives this many buses (one, like any other pick).
STARTING_BUSES_PER_PICK = 1
# Buses are plentiful in the marketplace: from the start and every year, each bus model on sale is
# topped up to at least this many in all (ten times the usual 2).
MARKETPLACE_BUS_MIN_STOCK = 20
# A bus line costs this share of a street-level rail line of the same length to build
# (halved from 0.5 on 15 December 2026).
BUS_LINE_COST_FRACTION = 0.25
# Train maintenance (each company's own trains, not a government matter): at each year end every
# train running on a line may need the workshop and runs on no line for the coming year (a turn).
# It cannot happen in a train's first TRAIN_MAINTENANCE_FREE_YEARS years; in its fifth year the
# chance is TRAIN_MAINTENANCE_FIRST_CHANCE, rising by TRAIN_MAINTENANCE_CHANCE_PER_YEAR each year
# after, up to TRAIN_MAINTENANCE_MAX_CHANCE.
TRAIN_MAINTENANCE_FREE_YEARS = 4
TRAIN_MAINTENANCE_FIRST_CHANCE = 0.02
TRAIN_MAINTENANCE_CHANCE_PER_YEAR = 0.01
TRAIN_MAINTENANCE_MAX_CHANCE = 0.30
# Old trains (13 December 2026): from OLD_TRAIN_WEAR_START_AGE a train wears out, its wear rising
# evenly from 0 to 1 at OLD_TRAIN_WEAR_FULL_AGE and on past it (to at most OLD_TRAIN_MAX_WEAR).
# A worn train
#  - needs the workshop more often: wear x OLD_TRAIN_EXTRA_WORKSHOP_CHANCE more (the extra at most
#    that much);
#  - costs a repair bill on each workshop trip: wear^2 x OLD_TRAIN_REPAIR_FARES_SHARE of a year's
#    fares per train on its line, plus wear x OLD_TRAIN_REPAIR_BASE (1830 dollars, inflated);
#  - is sued each year by the rail safety agency with chance wear (at most 1), for wear^2 x
#    OLD_TRAIN_SUIT_FARES_SHARE of those fares plus wear x OLD_TRAIN_SUIT_BASE (inflated).
# So a train runs at a profit until about 70 years old and at 100 loses about three times what
# it takes in fares.
OLD_TRAIN_WEAR_START_AGE = 40
OLD_TRAIN_WEAR_FULL_AGE = 100
OLD_TRAIN_MAX_WEAR = 2.0
OLD_TRAIN_EXTRA_WORKSHOP_CHANCE = 0.60
OLD_TRAIN_REPAIR_FARES_SHARE = 1.0
OLD_TRAIN_REPAIR_BASE = 1000
OLD_TRAIN_SUIT_FARES_SHARE = 2.0
OLD_TRAIN_SUIT_BASE = 3000
OLD_TRAIN_SAFETY_AGENCY = "Rail Safety Board"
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
MARKETPLACE_MAINTENANCE_WORKERS_PER_PLAYER = 30   # (before that factor; was 10)
# Replenishment target scales with year (e.g. 1.0 at 1830, MARKETPLACE_TARGET_MAX_MULTIPLIER at 2050)
MARKETPLACE_REPLENISHMENT_START_YEAR = 1830
MARKETPLACE_REPLENISHMENT_END_YEAR = 2050
MARKETPLACE_TARGET_MAX_MULTIPLIER = 2.5
# Locomotive replenishment starts slow and increases over time (like railcars)
# At 1830: LOCOMOTIVE_REPLENISHMENT_START, at 2050: 1.0
# Early-game locomotive restock probability scales from this (1830) to 1.0 (2050).
MARKETPLACE_LOCOMOTIVE_REPLENISHMENT_START = 0.15
# Guaranteed standalone copies when a vehicle type is first invented
MARKETPLACE_NEW_LOCOMOTIVE_COPIES = 1  # legacy floor for locomotives (halved from 3)
MARKETPLACE_NEW_VEHICLE_COPIES_PER_PLAYER = 2  # min copies = num_players * this (doubled from 1)
# Through this calendar year, only this fraction of replenishment shortfall is filled per turn.
MARKETPLACE_EARLY_REPLENISHMENT_END_YEAR = 1845
MARKETPLACE_EARLY_REPLENISHMENT_FACTOR = 0.6
# Railcars restock faster than other vehicles: the standalone railcar stock the marketplace keeps
# is this much larger, and each turn fills this much more of the early-game shortfall (capped at all of it).
MARKETPLACE_RAILCAR_REPLENISHMENT_MULTIPLIER = 2.0
# Boats restock on their own each year: every boat model on sale gets this many more copies,
# up to MARKETPLACE_BOAT_MAX_STOCK of it in stock.
MARKETPLACE_BOAT_REPLENISHMENT_PER_YEAR = 3
MARKETPLACE_BOAT_MAX_STOCK = 4
# Locomotives restock on their own too: each model on sale gets this many more copies a year
# while it has fewer than MARKETPLACE_LOCOMOTIVE_RESTOCK_MAX_STOCK in stock.
MARKETPLACE_LOCOMOTIVE_RESTOCK_PER_YEAR = 2
MARKETPLACE_LOCOMOTIVE_RESTOCK_MAX_STOCK = 12
# (A locomotive with a marketplace_restock_per_year of its own gets that many, up to its marketplace_start_stock if more.)
# Line construction speed: 2.0 = lines build in half the time (expedited)
LINE_BUILD_SPEED_MULTIPLIER = 1.0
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
    'ground': 1.0,
    'water': 1.0,
}

# Lawsuit excuses that need a real cause (lawsuit_causes.py). Noise Pollution: steam (coal or
# wood) engines at street level or elevated through the most crowded cells, from 1900.
# Environmental Damage: coal or wood smoke (and oil, i.e. diesel, from 1970) through them, from
# 1900. "Most crowded" = the top CONDUCT_COMPLAINT_DENSE_TOP_FRACTION of populated cells, for at
# least CONDUCT_COMPLAINT_MIN_DENSE_MILES of the line. Each year end a company with cause draws a
# complaint with CONDUCT_COMPLAINT_CHANCE per cause (one held at a time per cause).
NOISE_COMPLAINT_START_YEAR = 1900
ENVIRONMENTAL_COMPLAINT_START_YEAR = 1900
SMOKE_COMPLAINT_OIL_FROM_YEAR = 1970
CONDUCT_COMPLAINT_DENSE_TOP_FRACTION = 0.10
CONDUCT_COMPLAINT_MIN_DENSE_MILES = 0.25
CONDUCT_COMPLAINT_CHANCE = 0.5

# Government supplemental laws (beyond annual slate) and persistent news log size.
GOVERNMENT_RANDOM_LAW_FAVORABLE_CHANCE = 0.55
GOVERNMENT_RANDOM_LAW_UNFAVORABLE_CHANCE = 0.55
GOVERNMENT_RANDOM_LAW_EXTRA_FAVORABLE_CHANCE = 0.40
GOVERNMENT_RANDOM_LAW_EXTRA_UNFAVORABLE_CHANCE = 0.40
# The government's yearly tax audit against a company it does not favour: this chance a year, in a
# straight line between the listed years (flat outside them). Audits are likelier in the middle
# of the game (GOVERNMENT_RANDOM_LAW_EXTRA_UNFAVORABLE_CHANCE before and after).
TAX_AUDIT_CHANCE_BY_YEAR = {1850: 0.40, 1870: 0.70, 1990: 0.70, 2010: 0.40}


def tax_audit_chance(year: int) -> float:
    """Chance a year that the government orders a tax audit (mid-game audits are likelier)."""
    return _by_year(TAX_AUDIT_CHANCE_BY_YEAR, year)

# The government's wealth tax and property tax laws against one company fall more often on the
# companies doing better: each company still playing is picked with weight
# 1 + TAX_LAW_LEADER_EXTRA_WEIGHT x (its money / the richest company's money), halved for a company
# the government favours (no weight for money below zero).
TAX_LAW_LEADER_EXTRA_WEIGHT = 3.0

# --- Wealth tax (replaced the poll tax on 7 December 2026) ---
# Every company pays a yearly tax on its wealth: its cash less what it still owes on loans
# (nothing on wealth below zero). It is tiered like the income tax: each slice of wealth pays its
# own rate. Tier edges are in 1830 dollars and rise with inflation. These base rates go from 2% to
# 10% (wealth from, in 1830 dollars; base marginal rate), lowest first.
# (The base was 0.5% until later on 7 December 2026, then 2% times a share per tier; since
# 8 December 2026 these tiers are the base and laws move every tier alike.)
WEALTH_TAX_BASE_RATE = 0.02     # the lowest tier's base rate
WEALTH_TAX_BRACKETS = (
    (0, 0.02),          # the first $100,000
    (100000, 0.03),     # $100,000-$500,000
    (500000, 0.04),     # $500,000-$2,000,000
    (2000000, 0.06),    # $2,000,000-$5,000,000
    (5000000, 0.08),    # $5,000,000-$10,000,000
    (10000000, 0.10),   # over $10,000,000
)
# Wealth tax laws: each one adds WEALTH_TAX_LAW_STEP (0.1 of a percentage point) to every tier's
# rate, for one company (picked like the other tax laws: the companies doing better more often) or
# for every company at once. Cuts only undo raises (no tier goes below its base rate), and no
# slice ever pays more than WEALTH_TAX_MAX_MARGINAL_RATE. A company can also draft a law cutting
# its own (reduce_wealth_tax).
WEALTH_TAX_LAW_STEP = 0.001
WEALTH_TAX_MAX_MARGINAL_RATE = 0.15   # (12% until 20 December 2026)
# The lowest tier's rate runs from WEALTH_TAX_MIN_RATE (its base) to WEALTH_TAX_MAX_RATE (when every
# tier is at the 15% most).
WEALTH_TAX_MIN_RATE = WEALTH_TAX_BASE_RATE
WEALTH_TAX_MAX_RATE = WEALTH_TAX_MAX_MARGINAL_RATE
# Yearly chances of a raise, by year (in a straight line between the listed years, flat outside):
# much more common from 1845 to 1870.
WEALTH_TAX_LAW_CHANCE_BY_YEAR = {1844: 0.10, 1845: 0.60, 1870: 0.60, 1871: 0.10}
WEALTH_TAX_GLOBAL_LAW_CHANCE_BY_YEAR = {1844: 0.03, 1845: 0.30, 1870: 0.30, 1871: 0.03}
# Rare cuts: for one company the government favours (any company when it favours none), or for all.
WEALTH_TAX_CUT_CHANCE = 0.03
WEALTH_TAX_GLOBAL_CUT_CHANCE = 0.02


def wealth_tax_law_chance(year: int) -> float:
    """Chance a year that the government raises one company's wealth tax."""
    return _by_year(WEALTH_TAX_LAW_CHANCE_BY_YEAR, year)


def wealth_tax_global_law_chance(year: int) -> float:
    """Chance a year that the government raises every company's wealth tax."""
    return _by_year(WEALTH_TAX_GLOBAL_LAW_CHANCE_BY_YEAR, year)


# --- Tiered property tax (7 December 2026) ---
# The property tax per line and per vehicle is higher for a bigger company: (from the Nth, share
# of the base rate). Lines 1-5 pay the base rate, 6-15 1.5x, 16 and more twice; vehicles 1-20 the
# base rate, 21-60 1.5x, 61 and more twice.
PROPERTY_TAX_LINE_TIERS = ((1, 1.0), (6, 1.5), (16, 2.0))
PROPERTY_TAX_VEHICLE_TIERS = ((1, 1.0), (21, 1.5), (61, 2.0))
# Land is worth more where more people live: PROPERTY_TAX_POPULATION_SHARE of a line's property tax
# follows the people who live along it now (average per map cell), with the square root of their
# number: the normal tax at PROPERTY_TAX_REFERENCE_POPULATION, half of it in empty country, about
# twice it at 20,000 a cell. The rest of the tax is the same everywhere.
PROPERTY_TAX_POPULATION_SHARE = 0.5
PROPERTY_TAX_REFERENCE_POPULATION = 2000


def property_tax_population_factor(population: float) -> float:
    """A line's property tax where this many people live along it, as a factor of the base tax."""
    share = float(PROPERTY_TAX_POPULATION_SHARE)
    return 1.0 - share + share * (max(0.0, float(population)) / PROPERTY_TAX_REFERENCE_POPULATION) ** 0.5

# --- The Neighborhood Association (7 December 2026) ---
# An agency that sues the company that is winning. From NEIGHBORHOOD_ASSOCIATION_START_YEAR, each
# year with NEIGHBORHOOD_ASSOCIATION_SUE_CHANCE it sues the richest company still playing (by
# wealth: cash less loans owed), when at least two companies are playing and it has at least
# NEIGHBORHOOD_ASSOCIATION_MIN_LEAD times the wealth of the next richest. Its 1-5 lawyers face the
# company's free lawyers (as other agency suits); if it has more, the company pays
# NEIGHBORHOOD_ASSOCIATION_DAMAGES_SHARE of its wealth (at least the inflated minimum).
# (Damages share raised from 3% to 5% on 20 December 2026.)
NEIGHBORHOOD_ASSOCIATION_NAME = "Neighborhood Association"
NEIGHBORHOOD_ASSOCIATION_START_YEAR = 1835
NEIGHBORHOOD_ASSOCIATION_SUE_CHANCE = 0.40
NEIGHBORHOOD_ASSOCIATION_MIN_LEAD = 1.25
NEIGHBORHOOD_ASSOCIATION_DAMAGES_SHARE = 0.05
# Agency lawsuits (NIMBYs, EPA, government prosecutions over an excuse; 20 December 2026): an agency
# brings AGENCY_MIN_LAWYERS-AGENCY_MAX_LAWYERS lawyers (was 1-5). A company that loses pays
# AGENCY_SUIT_DAMAGES_BASE (1830 dollars, inflated, max x5.5) plus AGENCY_SUIT_WEALTH_SHARE of its
# wealth (cash less loans owed), never more than its cash (was $10 a year since 1830: $700 in 1900).
AGENCY_MIN_LAWYERS = 2
AGENCY_MAX_LAWYERS = 6
AGENCY_SUIT_DAMAGES_BASE = 2000
AGENCY_SUIT_WEALTH_SHARE = 0.02
NEIGHBORHOOD_ASSOCIATION_MIN_DAMAGES = 500
NEWS_LOG_MAX_ENTRIES = 120

# --- AI players (canonical strings for focus/difficulty; used by operations, ai, ai_training) ---
AI_FOCUSES = ('lobbying', 'marketplace', 'line_expansion', 'balanced')
AI_DIFFICULTIES = ('easy', 'medium', 'hard', 'challenge')
AI_DEFAULT_FOCUS = 'balanced'
# New games' AIs (and AIs that join later) play at this level unless another is chosen.
AI_DEFAULT_DIFFICULTY = 'hard'
# Challenge AIs' favourable seats in the National Congress count this much more when the
# government decides whom it favours (laws, taxes, grants, law votes).
AI_DIFFICULTY_GOVERNMENT_FAVOR_MULTIPLIER = {'challenge': 1.5}


def ai_government_favor_multiplier(player) -> float:
    """How much a company's favourable Congress influence counts (AI_DIFFICULTY_GOVERNMENT_FAVOR_MULTIPLIER
    by its AI difficulty); 1.0 for people."""
    if player is None or not getattr(player, 'is_ai', False):
        return 1.0
    diff = getattr(player, 'ai_difficulty', None) or AI_DEFAULT_DIFFICULTY
    return float(AI_DIFFICULTY_GOVERNMENT_FAVOR_MULTIPLIER.get(diff, 1.0))
# First N year-end settlements may run negative annual net while bootstrapping; after that every year must net positive.
AI_BOOTSTRAP_TURNS = 5
# An AI's first line (its first-turn opener) may cost at most this share of its money, keeping the
# rest for workers, vehicles and the years before the line earns. (It could spend all of it before
# 20 December 2026: cheaper building then just meant a bigger line and an empty purse.)
AI_FIRST_LINE_MAX_MONEY_SHARE = 0.5
# Calendar years from map/timeline start: looser payback / reserve heuristics so AIs can bootstrap like humans.
AI_EARLY_GROWTH_YEARS = 25
# During early growth, require est. annual profit * this >= build cost (vs 10 years after).
AI_EARLY_PAYBACK_YEARS = 16
# After bootstrap, new lines/extensions must pay back within this many years (stricter than early growth).
AI_SUSTAINED_PROFIT_PAYBACK_YEARS = 6
# Standard-map benchmark: AI vs human who takes no actions (only pays upkeep/taxes on starting assets).
AI_OUTLAST_IDLE_STARTING_MONEY = STARTING_MONEY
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
AI_STATION_TRANSFER_NAME_MAX_DISTANCE_M = 10.0
# Same owner + same name within this distance merges into one station (add line to existing stop).
STATION_MERGE_MAX_DISTANCE_M = 10.0
# Same player may reuse a station name when the existing stop with that name is within this distance (m).
STATION_DUPLICATE_NAME_MAX_DISTANCE_M = STATION_MERGE_MAX_DISTANCE_M
# Construction cost fraction when extending a same-name station within merge distance (vs full new stop).
STATION_MERGE_CONSTRUCTION_COST_FRACTION = 0.5
# Station construction cost in 1830 money (before inflation and the construction multiplier):
# a new stop, plus this much for each extra line it serves from the start. A third of the 250 / 125
# until 30 December 2026 (500 / 250 at first).
STATION_BASE_COST = 250 / 3     # (at street level: elsewhere times what track costs there, track_level_cost_factor)
STATION_ADDITIONAL_LINE_COST = 125 / 3
# Expanding an existing station to one of your lines that passes right by it costs
# STATION_ADDITIONAL_LINE_COST x STATION_MERGE_CONSTRUCTION_COST_FRACTION. A line can share a station
# only when its track is at most this far away from it.
STATION_SHARE_MAX_DISTANCE_M = 10.0
# AI lines must not come back to where they started: once a line is at least
# AI_LINE_RETURN_CHECK_MIN_LENGTH_GRID long, its two ends must be at least this share of its
# length apart (loops and U-turns back toward the start are refused).
AI_LINE_END_SEPARATION_MIN_SHARE = 0.3
AI_LINE_RETURN_CHECK_MIN_LENGTH_GRID = 1.0
# Annual line-maintenance savings per multi-line merged station hub (nominal; inflation applied in ops).
STATION_MERGE_MAINTENANCE_SAVINGS = RECURRING_COST_LEVEL * 50 * 1.3 * 1.2 * 1.5   # (recurring costs x1.2, then x1.5, on 20 December 2026) (x1.3 with the recurring costs on 18 December 2026)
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

# (Train operating costs are fuel plus flat crew and upkeep rates per train-hour: RESOURCE_* and
# TRAIN_HOUR_FLAT_RATES below.)

# Applied to all construction costs (line creation, extension, stations, upgrades, ferries): the
# game setting (1.00 = the normal price) times what the normal price is built on. (Until 24
# December 2026 the setting was 2.0 by default and its 4.0 was today's 1.00.)
CONSTRUCTION_COST_MULTIPLIER = 1.0
BASE_CONSTRUCTION_COST_FACTOR = 4.0
# Loans (loans.py): base yearly interest (set per game in Game Settings), plus up to
# LOAN_MAX_RISK_PREMIUM for borrowers unlikely to repay. Repaid in equal instalments over a
# term the borrower picks (LOAN_MIN_TERM_YEARS-LOAN_MAX_TERM_YEARS); each year past the minimum
# adds LOAN_TERM_PREMIUM_PER_YEAR to the rate. Assets are seized after LOAN_SEIZURE_DEBT_YEARS
# year ends in debt.
# A new loan's rate: this (very low) base rate for a borrower sure to repay, plus up to
# LOAN_MAX_RISK_PREMIUM the less likely repayment is. Set once when the loan is taken.
LOAN_BASE_INTEREST_RATE = 0.006  # (was 0.5%, before that 1%, then 2%)
LOAN_MAX_RISK_PREMIUM = 0.10  # (was 0.25: risky borrowers pay less extra)
# Every new loan's whole rate (base + risk + term premiums) is multiplied by this (halved).
LOAN_INTEREST_MULTIPLIER = 0.5
LOAN_MIN_TERM_YEARS = 20
LOAN_MAX_TERM_YEARS = 40
LOAN_TERM_YEARS = LOAN_MIN_TERM_YEARS  # default term
LOAN_TERM_PREMIUM_PER_YEAR = 0.001
# AI companies borrow to keep about this much cash (1830 money) when the lender thinks they are
# likely enough to repay, and pay loans off early once they hold several times that.
AI_LOAN_TARGET_CASH = 15000
# AI companies borrow only when they need to (loans cost money): to cover their losses for
# AI_LOAN_DISTRESS_RUNWAY_YEARS, or when almost broke. Early in the game (the first
# AI_EARLY_LOAN_YEARS years) one losing money covers AI_EARLY_LOAN_RUNWAY_YEARS of losses instead,
# accepts offers down to AI_EARLY_LOAN_MIN_REPAYMENT_CHANCE, takes the longest term (smallest
# payments) and repays nothing early.
AI_EARLY_LOAN_YEARS = 10
AI_EARLY_LOAN_RUNWAY_YEARS = 4
AI_EARLY_LOAN_MIN_REPAYMENT_CHANCE = 0.3
# An AI company whose cash would last fewer years than this at last year's loss borrows to cover
# that many years, accepting offers down to AI_LOAN_DISTRESS_MIN_REPAYMENT_CHANCE.
AI_LOAN_DISTRESS_RUNWAY_YEARS = 2
AI_LOAN_DISTRESS_MIN_REPAYMENT_CHANCE = 0.15
# Below this much cash (1830 money) an AI company counts as almost broke and borrows.
AI_LOAN_ALMOST_BROKE_CASH = 5000
# An AI company also borrows, on the longest term, to build a line it is sure will pay when its own
# money does not reach: when the line's cautiously estimated profit (after costs and tax,
# AI_EARLY_NEAR_YEARS years on) covers the yearly payment AI_BUILD_LOAN_COVER times and earns the
# price back within AI_BUILD_LOAN_PAYBACK_YEARS years, and lenders rate repayment at least
# AI_BUILD_LOAN_MIN_REPAYMENT_CHANCE. A company that is stagnating (no new line for
# AI_STAGNATION_YEARS and, after its first AI_EARLY_LOAN_YEARS years, no profit or one that grew less
# than AI_STAGNATION_GROWTH times in AI_STAGNATION_PROFIT_YEARS years) is bolder, while lenders still trust
# it: the STAGNATING values, a search every year among all its kinds of line (AI_MAJOR_PROJECT_KINDS of them,
# railways first, lines up to AI_RICH_LINE_MAX_MILES long) in AI_MAJOR_PROJECT_SECONDS, and a loan large enough to
# keep AI_LOAN_TARGET_CASH and AI_MAJOR_PROJECT_YEARS_HELD years of losses in hand. The loan also covers
# the vehicles its profit counts on (AI_BUILD_LOAN_VEHICLE_MONEY each when none is for sale) and AI_BUILD_LOAN_YEARS_HELD years of
# losses and payments. A search takes up to AI_BUILD_LOAN_SEARCH_SECONDS of the turn clock; after one
# that found nothing it waits AI_BUILD_LOAN_RETRY_YEARS.
AI_BUILD_LOAN_COVER = 2.0
AI_BUILD_LOAN_PAYBACK_YEARS = 10
AI_BUILD_LOAN_MIN_REPAYMENT_CHANCE = 0.4
AI_BUILD_LOAN_STAGNATING_COVER = 1.25
AI_BUILD_LOAN_STAGNATING_REPAYMENT_CHANCE = 0.15
AI_STAGNATION_YEARS = 2
AI_STAGNATION_GROWTH = 1.1
AI_STAGNATION_PROFIT_YEARS = 3
AI_MAJOR_PROJECT_KINDS = 4
# A company in need must live to see its new line open: the years held are at least those the building takes,
# and an unfinished line costs about this share of its price a year (upkeep and property tax).
AI_UNFINISHED_LINE_COST_SHARE = 0.5
AI_MAJOR_PROJECT_YEARS_HELD = 4
AI_MAJOR_PROJECT_SECONDS = 60.0
AI_BUILD_LOAN_VEHICLE_MONEY = 3000
AI_BUILD_LOAN_YEARS_HELD = 2
AI_BUILD_LOAN_SEARCH_SECONDS = 30.0
AI_BUILD_LOAN_RETRY_YEARS = 2
# A company past its first years with cash for this many years of last year's loss invests as if it
# had made money (its idle cash, through the wealth tax, is usually what costs it).
AI_SMALL_LOSS_YEARS = 20
# When lenders refuse the whole amount an AI wants, it asks again for this share of it (down to
# the smallest loan offered) instead of borrowing nothing.
AI_LOAN_SHRINK_FACTOR = 0.7
# Help for AI companies that lost money last year: grants and lenders' repayment estimates are
# this much more favourable (more for bigger losses relative to costs).
LOSING_AI_AID_BOOST_MIN = 1.2
LOSING_AI_AID_BOOST_MAX = 1.4
# Government grants (transit subsidies, relief grants, government funding) are this much larger.
GRANT_SIZE_MULTIPLIER = 1.5
# Yearly chance that a company the government does not favour still gets its grant, when it
# broke even last year (companies that made money get none).
GOVERNMENT_RELIEF_GRANT_CHANCE = 0.25
# A company (people and AIs alike) that lost money last year gets that grant with the chance of
# its tier: (loss as a share of its year's costs from, chance), lowest first.
GOVERNMENT_RELIEF_GRANT_CHANCE_TIERS = (
    (0.0, 0.40),    # lost under 10% of its costs
    (0.10, 0.55),   # 10-25%
    (0.25, 0.70),   # 25-50%
    (0.50, 0.85),   # half its costs or more
)
# Money an AI company keeps back from everything it buys: its base amounts by the game's age times this
# (they were set when recurring costs were three times as high), or this share of a year's costs if it made
# money last year (a whole year's otherwise), whichever is more.
AI_RESERVE_LEVEL = 0.4
AI_RESERVE_COSTS_SHARE_IN_PROFIT = 0.35
# AI companies with idle cash expand quickly: above this reserve (1830 money) they try one extra
# line per AI_CASH_EXPANSION_MONEY_PER_LINE each turn, up to the per-turn maximum.
AI_CASH_EXPANSION_RESERVE = 10000
AI_CASH_EXPANSION_MONEY_PER_LINE = 8000
AI_CASH_EXPANSION_MAX_LINES_PER_TURN = 10
# A company's first years (from the start, or from when it joined): it keeps back less and opens
# more lines, before the best places are taken.
AI_EARLY_EXPANSION_YEARS = 6
AI_EARLY_EXPANSION_RESERVE = 15000
AI_EARLY_EXPANSION_MONEY_PER_LINE = 5000
# Fares take years to build up: each line that does not yet earn holds back this much more of the
# company's money (a train costs far more a year to keep than a coach).
AI_EARLY_HOLD_PER_RAIL_LINE = 8000
AI_EARLY_HOLD_PER_ROAD_LINE = 4000
# A company making no money with more than AI_IDLE_CASH (1830 money, inflated) in hand, enough for
# AI_IDLE_CASH_LOSS_YEARS years of its loss, may have this many on the way: idle money is taxed every year.
AI_IDLE_CASH = 40000
AI_IDLE_CASH_LOSS_YEARS = 10
AI_IDLE_CASH_LINES_AT_ONCE = 4
AI_EARLY_LINES_AT_ONCE = 2      # lines a new company may have on the way before it makes money
# (once a line has a full year behind it: this many years of what it lost instead, if less)
AI_EARLY_HOLD_LOSS_YEARS = 3
# A new line must leave a new company this many years of its losses (all its lines, workers and
# taxes together) and of what the line itself should lose in its first years (as fares are
# AI_EARLY_NEAR_YEARS on); half as many for a line that should earn by then, as it cuts them.
AI_EARLY_LOSS_YEARS_HELD = 4
AI_EARLY_NEAR_YEARS = 3
# Longest new line, in miles, of a company with idle cash (its specialty's longest if that is more):
# once the centre is full of lines, the places left without one are further out.
AI_RICH_LINE_MAX_MILES = 9.0
# The cash expansion (and help for full lines) gets its own time on top of the normal turn: a line
# search on a large street map can take a minute, so it would otherwise never run. Seconds per
# extra line it may open, and the most extra time one turn can take.
AI_CASH_EXPANSION_SECONDS_PER_LINE = 30.0
AI_CASH_EXPANSION_MAX_EXTRA_SECONDS = 90.0
# AI searches for new lines and extensions stop once they have found enough, instead of running
# until the turn clock is out: this many good new lines/extensions a turn (plus the extra lines
# a cash-rich company may open), a line search given up after this many misses in a row, and
# each line's extension search done at most this many times a turn when it finds nothing.
AI_SEARCH_ENOUGH_GOOD_BUILDS = 2
# Every AI company keeps a few lawyers (to fight lawsuits), whatever its focus, once it makes
# money: {years since the game started: lawyers}. Lobbying-focused companies keep more.
AI_BASE_LAWYERS_BY_YEARS = {5: 1, 20: 2}
AI_SEARCH_MAX_FAILED_LINE_SEARCHES = 2
# A search that has picked its best pairs of places gets at least this long on the turn clock to find
# routes between them (AI_ROUTE_TIME_TIMES times a turn): choosing the pairs can use up the search's time.
AI_ROUTE_SECONDS = 10.0
AI_ROUTE_TIME_TIMES = 2
# One search for a new line draws places at random up to this many times, until it has this many
# pairs of them worth joining; the best are tried first.
AI_NEW_LINE_SEARCH_DRAWS = 8
AI_NEW_LINE_ENOUGH_PAIRS = 6
AI_SEARCH_MAX_FAILED_EXTENSIONS_PER_LINE = 1
# While coaches are drawn by horses (up to AI_HORSE_BUS_LAST_YEAR) only routes between busy places pay.
# AI bus lines are then this long (miles), whatever the company's kind of bus line, and join two of the
# AI_HORSE_BUS_PLACES most populated places.
AI_HORSE_BUS_LAST_YEAR = 1904
AI_HORSE_BUS_MIN_MILES = 0.6
AI_HORSE_BUS_MAX_MILES = 7.5
AI_HORSE_BUS_PLACES = 40
# (and must be expected to make this much a year, at 1830 prices: they lose money until travel has grown)
AI_HORSE_BUS_MIN_PROFIT = 1000
# A company opens with a line expected to pay: of one of its own kinds, else in-city rail. Each kind
# gets at least this much time on the turn clock. (If none would pay it opens with the best railway there is.)
AI_PAYING_OPENER_SECONDS = 45.0
# A company in its first years that does not make money yet puts at most this share of its money in one
# railway, and more than AI_EARLY_RAIL_LINE_SURE_MONEY_SHARE of it only in one that should pay its price
# back in 10 years at what it earns AI_EARLY_NEAR_YEARS years from now, not in the long run.
AI_EARLY_RAIL_LINE_MAX_MONEY_SHARE = 0.3
AI_EARLY_RAIL_LINE_SURE_MONEY_SHARE = 0.1
# One whose lines all lose money may put this share in a railway that should pay its price back in
# AI_RESCUE_RAIL_LINE_PAYBACK_YEARS years at those near earnings: waiting costs it the money anyway.
AI_RESCUE_RAIL_LINE_MAX_MONEY_SHARE = 0.6
AI_RESCUE_RAIL_LINE_PAYBACK_YEARS = 5
AI_RESCUE_LOSS_YEARS_HELD = 2       # (it keeps this many years of its losses in hand)
# During the cash expansion a new line only has to pay back its cost within this many years.
AI_CASH_EXPANSION_PAYBACK_YEARS = 40
# Government favour leans away from richer companies: at elections a seat changing hands goes to
# a company richer than its fair share of all the money with less weight (down to this at full
# dominance; 1.0 = no change), and its favourable seats are kept less often (retention reduced by
# up to this much). Companies poorer than their fair share get up to this much more weight.
GOVERNMENT_WINNER_SEAT_WEIGHT_MIN = 0.2
GOVERNMENT_WINNER_RETENTION_PENALTY = 0.6
GOVERNMENT_POOR_SEAT_WEIGHT_BONUS = 0.5
# Every seat of the National Congress but the leader's has a district (districts.py). A company
# serves it with a station there on a line that runs vehicles. Its representative leans slightly
# toward such a company: when the seat changes hands at an election the company's chance counts
# 1 + DISTRICT_SERVICE_SEAT_WEIGHT_BONUS times, a seat it holds is kept that much more often
# (DISTRICT_SERVICE_RETENTION_BONUS) and lobbying the seat succeeds more often
# (DISTRICT_SERVICE_LOBBY_BONUS). The districts are drawn again after an election once the largest
# has more than DISTRICT_REDRAW_UNEVENNESS times the average number of people.
DISTRICT_SERVICE_SEAT_WEIGHT_BONUS = 0.25
DISTRICT_SERVICE_RETENTION_BONUS = 0.05
DISTRICT_SERVICE_LOBBY_BONUS = 0.05
DISTRICT_REDRAW_UNEVENNESS = 1.5
# Natural disasters pick lines and stations of the richer half of the companies this much more
# often (1.25 = 25% more likely).
DISASTER_TOP_HALF_TARGET_WEIGHT = 1.25
# Each maintenance worker on a line makes a disaster this much less likely to hit it (multiplied
# per worker), never below DISASTER_MAINTENANCE_MIN_FACTOR of the usual chance.
DISASTER_MAINTENANCE_WORKER_REDUCTION = 0.15
DISASTER_MAINTENANCE_MIN_FACTOR = 0.25
# Line (and station) quality from maintenance workers has diminishing returns: n workers add
# MAINTENANCE_QUALITY_MAX_GAIN * (1 - e^(-n / MAINTENANCE_QUALITY_WORKER_SCALE)), which approaches
# the gain but never reaches it (1 worker about +0.31, 5 about +1.13, 10 about +1.62, 20 about
# +1.93). Was +0.1 a worker up to a hard cap of +2.0 (20 December 2026; scale 15, then 7 the same day, 6 from 30 December 2026).
MAINTENANCE_QUALITY_MAX_GAIN = 2.0
MAINTENANCE_QUALITY_WORKER_SCALE = 6.0


def maintenance_quality_gain(workers) -> float:
    """Quality that this many working maintenance workers add (approaches MAINTENANCE_QUALITY_MAX_GAIN)."""
    import math
    n = max(0.0, float(workers or 0))
    return MAINTENANCE_QUALITY_MAX_GAIN * (1.0 - math.exp(-n / MAINTENANCE_QUALITY_WORKER_SCALE))


# No natural disaster in a game's first this many years (the first comes at random after that).
FIRST_DISASTER_EARLIEST_YEARS = 10
# After DISASTER_MORE_LIKELY_AFTER_YEAR natural disasters come this many times as often (about
# every 20-30 years instead of 40-60 at the default frequency).
DISASTER_MORE_LIKELY_AFTER_YEAR = 1840
DISASTER_LATE_FREQUENCY_MULTIPLIER = 2.0
# Random events (natural and rare disasters, population swings, wars, economic booms and
# downturns) come RANDOM_EVENT_CHANCE_MULTIPLIER times as often as their own chances say, and
# more often as time goes on: RANDOM_EVENT_ERA_STEP more from RANDOM_EVENT_FIRST_ERA_YEAR, and as
# much more again every RANDOM_EVENT_ERA_YEARS after (x1.5 before 1850, x1.75 from 1850, x2 from
# 1900, x2.25 from 1950, x2.5 from 2000).
RANDOM_EVENT_CHANCE_MULTIPLIER = 1.5
RANDOM_EVENT_FIRST_ERA_YEAR = 1850
RANDOM_EVENT_ERA_YEARS = 50
RANDOM_EVENT_ERA_STEP = 0.25


def random_event_chance_multiplier(year) -> float:
    """How many times as often random events come in ``year`` (see RANDOM_EVENT_CHANCE_MULTIPLIER)."""
    year = int(year)
    eras = 0
    if year >= int(RANDOM_EVENT_FIRST_ERA_YEAR):
        eras = 1 + (year - int(RANDOM_EVENT_FIRST_ERA_YEAR)) // max(1, int(RANDOM_EVENT_ERA_YEARS))
    return float(RANDOM_EVENT_CHANCE_MULTIPLIER) + float(RANDOM_EVENT_ERA_STEP) * eras


# Economic events (events.EconomicEvent): booms, busts, recessions and depressions, each of
# severity 1 to 5. They change how many trips people make (commuters lose or find work), so
# every line's riders rise or fall together. In a year with no economic event running (and none
# just ended) one starts with ECONOMIC_EVENT_CHANCE (times the random event multiplier above).
ECONOMIC_EVENT_CHANCE = 0.06
# Years after one ends before the next can start.
ECONOMIC_EVENT_MIN_GAP_YEARS = 1
# Share of trips lost at a downturn's worst, by severity. 5 is the Great Depression: US transit
# ridership fell about 30% from 1929 to 1933.
ECONOMIC_DOWNTURN_TRIP_LOSS = {1: 0.04, 2: 0.08, 3: 0.13, 4: 0.20, 5: 0.30}
# Share of trips gained at a boom's height, by severity.
ECONOMIC_BOOM_TRIP_GAIN = {1: 0.03, 2: 0.05, 3: 0.08, 4: 0.11, 5: 0.15}
# How likely each severity is when an event starts (1 most often).
ECONOMIC_SEVERITY_WEIGHTS = {1: 35, 2: 28, 3: 20, 4: 12, 5: 5}
# No two severity-5 downturns within this many years.
ECONOMIC_SEVERE_DOWNTURN_MIN_GAP_YEARS = 60
# Each kind: how often it comes (weight), whether riders rise ('boom') or fall, its length in
# years by severity, and the year its effect is strongest (as a share of its length: 0 at once,
# 0.5 halfway). Effects build up to that year and wear off after it.
ECONOMIC_EVENT_TYPES = {
    'Economic Boom': {
        'weight': 40, 'boom': True,
        'years': {1: 3, 2: 3, 3: 4, 4: 5, 5: 7}, 'peak_at': 0.5,
        'description': "Business is booming: factories hire, wages rise and more people ride to work",
    },
    'Market Bust': {
        'weight': 20, 'boom': False,
        'years': {1: 2, 2: 2, 3: 3, 4: 3, 5: 4}, 'peak_at': 0.0,
        'description': "Speculation collapses into a financial panic: banks fail and businesses lay off workers",
    },
    'Recession': {
        'weight': 30, 'boom': False,
        'years': {1: 2, 2: 3, 3: 3, 4: 4, 5: 5}, 'peak_at': 0.3,
        'description': "The economy shrinks: firms cut jobs and fewer people travel to work",
    },
    'Depression': {
        'weight': 10, 'boom': False,
        'years': {1: 4, 2: 5, 3: 6, 4: 8, 5: 10}, 'peak_at': 0.4,
        'description': "A long depression sets in: mass unemployment empties offices, factories and trains",
    },
}


# Rare disasters (events.RareDisasterEvent): epidemics, pandemics and civil disorder strike at
# random, but only in years when they could happen. Each type: the years it can strike (None: to
# the end of the game), its chance in each of those years (times the game's natural disaster
# frequency), the fewest years between two of it, and its effects year by year from the year it
# strikes: the share of the population lost, the share of line profits lost (people stay home),
# and the share of lines and stations damaged (the year it strikes).
RARE_DISASTER_TYPES = {
    # Cholera came with crowded cities and dirty water, until sewers, clean water and germ
    # theory ended the epidemics in the 1870s-80s.
    'Cholera Epidemic': {
        'years': (1830, 1880), 'chance': 0.05, 'min_gap': 10,
        'population_reduction': (0.04, 0.02, 0.01), 'profit_reduction': (0.15, 0.05),
        'infrastructure_damage': 0.0,
        'description': "Cholera spreads through the crowded city; people die or flee, and many avoid crowded cars",
    },
    # A pandemic needs fast travel around the world (the first spread by rail and steamship, in
    # 1889). Deadly before modern medicine (1950); from 1990 people can work from home, so
    # ridership falls much further and comes back slowly.
    'Global Pandemic': {
        'years': (1889, None), 'chance': 0.012, 'min_gap': 25,
        'population_reduction': {1889: (0.04, 0.02, 0.01), 1950: (0.005, 0.003)},
        'profit_reduction': {1889: (0.30, 0.10), 1990: (0.65, 0.45, 0.30, 0.15)},
        'infrastructure_damage': 0.0,
        'description': "A pandemic sweeps the world; people fall ill and stay away from crowded transit",
    },
    # Riots can break out in any era; rioters wreck stations and tear up track.
    'Civil Disorder': {
        'years': (1830, None), 'chance': 0.02, 'min_gap': 8,
        'population_reduction': (), 'profit_reduction': (0.25,),
        'infrastructure_damage': 0.10,
        'description': "Riots break out across the city; rioters wreck stations and tear up track",
    },
    # Strikes one small area (hostile_attack.py): all track within radius_miles is wrecked, and
    # area_population_loss of the people at its centre leave (half that share at its rim). It
    # hits a special location (an airport, a landmark) with special_location_chance for each one
    # open, at most special_location_max_chance.
    'Hostile Attack': {
        'years': (1830, None), 'chance': 0.012, 'min_gap': 12,
        # While a war is on: this chance each year (not raised by the random event multiplier),
        # however lately the last one was.
        'war_chance': 0.10,
        'population_reduction': (), 'profit_reduction': (),
        'infrastructure_damage': 0.0, 'local': True,
        'radius_miles': 0.6, 'area_population_loss': 0.4, 'special_location_chance': 0.15,
        'special_location_max_chance': 0.6,
        'description': "A hostile attack wrecks everything within a small area, and people flee it",
    },
}


# The anti-transit party holds the National Congress seats that favour no company. It acts as a
# separate player: it starts weak, its funds grow every year, and it spends them lobbying seats
# away from the transit companies (the most influential first) and suing the companies (the
# richest first). Companies can lobby its seats like any other.
ANTI_TRANSIT_PARTY_NAME = 'Anti-Transit Party'
ANTI_TRANSIT_PARTY_START_FUNDS = 1000
# Its income a year: this (in 1830 dollars, rising with inflation) times
# (1 + ANTI_TRANSIT_PARTY_INCOME_GROWTH) for every year since the game started.
ANTI_TRANSIT_PARTY_BASE_INCOME = 1500   # (raised 50% on 13 December 2026; was 1,000)
ANTI_TRANSIT_PARTY_INCOME_GROWTH = 0.05
# Lawsuit damages are each cause's base damages (lawsuit.py) times this, rising with inflation;
# court costs (10% of the damages for each side) and reparations follow them.
LAWSUIT_DAMAGES_MULTIPLIER = 1.5   # (raised 50% on 13 December 2026)
# Election weight for a changing seat (each company's is about 1): weak at first, then growing.
ANTI_TRANSIT_PARTY_START_SEAT_WEIGHT = 1.0   # (was 0.3: it now starts with a real base, like a company)
ANTI_TRANSIT_PARTY_SEAT_WEIGHT_GROWTH = 0.01
ANTI_TRANSIT_PARTY_MAX_SEAT_WEIGHT = 1.5
# Chance it keeps each of its seats at an election.
ANTI_TRANSIT_PARTY_SEAT_RETENTION = 0.5   # (was 0.3)
# Each year it spends up to these shares of its funds on lobbying seats and on lawsuits.
ANTI_TRANSIT_PARTY_LOBBY_SHARE = 0.5
ANTI_TRANSIT_PARTY_LAWSUIT_SHARE = 0.3
# A lawsuit costs this much per lawyer (1830 dollars, rising with inflation); it brings up to
# 1 + one more lawyer every ANTI_TRANSIT_PARTY_YEARS_PER_LAWYER years, at most
# ANTI_TRANSIT_PARTY_MAX_LAWYERS, and files at most ANTI_TRANSIT_PARTY_MAX_LAWSUITS a year.
ANTI_TRANSIT_PARTY_LAWSUIT_COST_PER_LAWYER = 500
ANTI_TRANSIT_PARTY_YEARS_PER_LAWYER = 10
ANTI_TRANSIT_PARTY_MAX_LAWYERS = 10
ANTI_TRANSIT_PARTY_MAX_LAWSUITS = 3
# Laws of its own (20 December 2026): each year it spends up to ANTI_TRANSIT_PARTY_DRAFT_SHARE of
# its funds drafting at most ANTI_TRANSIT_PARTY_MAX_DRAFTS laws, one against each of the richest
# companies (by wealth), each picked at random from ANTI_TRANSIT_PARTY_DRAFT_LAWS (those that would
# still do something to that company). A draft needs ANTI_TRANSIT_PARTY_DRAFT_COST_PER_LAWYER per
# lawyer (inflated; as many lawyers as it brings to a lawsuit). Like a company's draft it takes a
# year, then goes to the government: its seats (and the leader, if it holds it) vote for it, the
# target's seats against, the other companies' seats abstain; the usual law committee pass chance
# (lawyers help as for a company's draft).
ANTI_TRANSIT_PARTY_DRAFT_SHARE = 0.2
ANTI_TRANSIT_PARTY_MAX_DRAFTS = 2
ANTI_TRANSIT_PARTY_DRAFT_COST_PER_LAWYER = 500
ANTI_TRANSIT_PARTY_DRAFT_LAWS = ('audit_target', 'increase_property_tax_5', 'add_lawsuit_excuse', 'worker_protection')
# Bills its seats always vote for: raising taxes on transit companies (a permanent property tax
# increase, a tax audit) and adding a lawsuit excuse against them. They vote against every
# other bill, tax cuts included.
ANTI_TRANSIT_PARTY_SUPPORTED_LAWS = frozenset({'increase_property_tax_5', 'audit_target', 'add_lawsuit_excuse',
                                               'worker_protection', 'property_tax_law'})
# Worker protection laws raise the least pay (salary multiplier) workers accept by
# WORKER_PROTECTION_LAW_RAISE (compounding), up to WORKER_PAY_FLOOR_MAX (the highest pay that can be
# set). They do not raise pay: a company paying less than the new least pay gets a strike warning
# and has a year to pay more. A law against one company passes like a tax audit (the government's
# yearly law against a company it does not favour, with GOVERNMENT_RANDOM_LAW_EXTRA_UNFAVORABLE_CHANCE,
# or drafted and lobbied for by a company). The anti-transit party brings a law for every company
# with WORKER_PROTECTION_GLOBAL_BILL_CHANCE a year; its seats vote for it and every company's seats
# against, with the usual law committee pass chance.
WORKER_PROTECTION_LAW_RAISE = 0.05
WORKER_PAY_FLOOR_MAX = 20.0   # (5x until 28 December 2026)
WORKER_PROTECTION_GLOBAL_BILL_CHANCE = 1.0
# Property tax laws (from PROPERTY_TAX_LAW_START_YEAR), passed the same way as worker protection
# laws: one against a company the government does not favour as often as a tax audit, and the
# anti-transit party's yearly bill for every company (PROPERTY_TAX_GLOBAL_BILL_CHANCE). Each raises
# the company's property tax by PROPERTY_TAX_LAW_RAISE for good (compounding), up to
# PROPERTY_TAX_LAW_MAX_FACTOR times.
PROPERTY_TAX_LAW_START_YEAR = 1840
PROPERTY_TAX_LAW_RAISE = 0.02   # (5% until 7 December 2026)
PROPERTY_TAX_LAW_MAX_FACTOR = 5.0
PROPERTY_TAX_GLOBAL_BILL_CHANCE = 1.0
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
# Rent (line_rent.py): a train line built on top of another company's, at the same level, pays that
# company this share of the shared stretches' upkeep for each of its trains, and no upkeep there; a line that stops at a
# station of the Public Transit Authority pays it this share of the station's upkeep and no other.
TRACK_RENT_SHARE = 0.5
STATION_RENT_SHARE = 0.5
PUBLIC_TA_STATION_SPACING_MILES = 1.0   # (stations the Authority opens on its train lines)
TRACK_UPKEEP_PER_UNIT = 50   # yearly upkeep of a grid unit of track, before the multiplier below
LINE_MAINTENANCE_COST_MULTIPLIER = LINE_UPKEEP_LEVEL * RECURRING_COST_LEVEL * 3.5 * 0.85 * 1.2 * 0.9 * 1.05 * 0.9 * 1.1 * 0.9 * 1.1 * 1.4 * 1.2 * 1.5 * 1.3 * 1.2 * 1.5 * 0.5   # 9.75 (halved later on 20 December 2026) (19.5 after recurring costs x1.2, then x1.5, on 20 December 2026; was 10.83) (recurring costs x1.3 on 18 December 2026) (recurring costs x1.5 on 16 December 2026; recurring costs raised 20% on 13 December 2026, after 40% earlier that day; raised 10% on 13 December 2026; recurring costs cut 10% on 12 December 2026; raised 10% on 11 December 2026; cut 10% on 7 December 2026, night; raised 5% later on 7 December 2026; cut 10% on 7 December 2026; raised 20% on 6 December 2026; was 2.975x, 5x, 3x, 2x, 4.56x, 2.28x, 4.5x and 3.5x)
# Building a line or extension costs this many times the base construction cost.
LINE_CONSTRUCTION_COST_MULTIPLIER = 1.575  # +40%, x1.5, then 3/4
# On top of that, by kind of line: train lines (and their extensions) cost three times as much,
# bus and ferry lines a quarter (16 December 2026).
TRAIN_LINE_CONSTRUCTION_COST_FACTOR = 3.0
BUS_FERRY_LINE_CONSTRUCTION_COST_FACTOR = 0.25


def line_construction_cost_factor(is_bus_or_ferry: bool) -> float:
    """Construction cost factor for a train line, or for a bus or ferry line."""
    return BUS_FERRY_LINE_CONSTRUCTION_COST_FACTOR if is_bus_or_ferry else TRAIN_LINE_CONSTRUCTION_COST_FACTOR
# New vehicles cost this many times their catalog base price (vehicle_presets).
VEHICLE_PRICE_MULTIPLIER = 1.125  # x1.5, then 3/4
# Yearly trainset maintenance is the vehicles' own maintenance cost times this (tripled, halved,
# doubled, 3/4 twice, halved, doubled, x1.5, x0.9, doubled, halved, doubled, then set to 2x).
VEHICLE_MAINTENANCE_COST_MULTIPLIER = RECURRING_COST_LEVEL * 2.75 * 0.85 * 1.2 * 0.9 * 1.05 * 0.9 * 1.1 * 0.9 * 1.4 * 1.2 * 1.5 * 1.3 * 1.2 * 1.5   # 13.93 (recurring costs x1.2, then x1.5, on 20 December 2026; was 7.738) (recurring costs x1.3 on 18 December 2026) (recurring costs x1.5 on 16 December 2026; recurring costs raised 40%, then 20%, on 13 December 2026; cut 10% on 12 December 2026; raised 10% on 11 December 2026; cut 10% on 7 December 2026, night; raised 5% later on 7 December 2026; cut 10% on 7 December 2026; raised 20% on 6 December 2026; was 2.3375x, 3x, before that 2x, then 2.75x)
STREET_CAR_WEIGHT_FACTOR = 0.5   # horsecars, trolleys and LRVs: this share of the weight reckoned by their seats (track wear: vehicle.estimated_weight_tons)
STREET_CAR_MAINTENANCE_FACTOR = 1.0 / 3.0   # horsecars, trolleys and LRVs: this share of their maitnance_costs (30 December 2026)
# Train operating cost = fuel (resources) plus the flat crew and upkeep rates per train-hour
# (TRAIN_HOUR_FLAT_RATES, below). Every vehicle in service pays its fuel's price for
# every hour it runs on its line's timetable (train-hours: the vehicles a period's schedule keeps
# busy, from the line's round-trip time, x the hours of that period). Idle vehicles and vehicles
# in the yard burn nothing. Price per train-hour = RESOURCE_BASE_PRICES x the year's adjustment
# (resource_year_adjustment) x RESOURCE_COST_MULTIPLIER x inflation (max x20,
# RESOURCE_INFLATION_MAX_FACTOR). Horses (Food) need feeding too.
RESOURCE_BASE_PRICES = {   # (31 December 2026: food cut 25%, from 30; every other fuel raised 25%)
    'Coal': 62.5,
    'Wood': 37.5,
    'Oil': 100,
    'Electricity': 62.5,
    'Gasoline': 112.5,
    'Hydrogen': 125,
    'Food': 22.5,
}
# Per train-hour: was 2.0 per vehicle per year; charged per train-hour that would be thousands
# of times more, so cut to fit the game's fares (0.0025: coal about $0.10 a train-hour in 1830),
# then cut to a third (coal about $0.033), doubled (coal about $0.067), then cut 15% (coal about $0.057).
RESOURCE_COST_MULTIPLIER = RECURRING_COST_LEVEL * 0.0025 / 3 * 2 * 0.85 / 2 * 1.05 * 0.8 * 0.9 * 1.1 * 1.4 * 1.2 * 1.5 * 1.3 * 1.2 * 1.5 * 0.8   # (running costs x4/5 later on 20 December 2026) (recurring costs x1.2, then x1.5, on 20 December 2026) (recurring costs x1.3 on 18 December 2026) (recurring costs x1.5 on 16 December 2026) (recurring costs raised 40%, then 20%, later on 13 December 2026; operating costs raised 10% on 13 December 2026; recurring costs cut 10% on 12 December 2026; cut 20% on 7 December 2026, night; raised 5% on 7 December 2026; halved on 6 December 2026, rising faster: below)
# Fuel, crew and upkeep prices rise with inflation up to this factor by the end of the timeline
# (was 5.5, like the other running costs; raised so running trains keeps getting dearer as fares
# rise: x2.7 by 1850, x7 by 1900, x20 by 2050).
RESOURCE_INFLATION_MAX_FACTOR = 20.0
# Fuel alone rises faster: up to this factor by the end of the timeline (half price in 1830,
# about the old price by 1900, the same by 2050). Crew and upkeep keep RESOURCE_INFLATION_MAX_FACTOR.
FUEL_INFLATION_MAX_FACTOR = 40.0


def resource_year_adjustment(resource: str, year: int) -> float:
    """How a fuel's price moves with history (coal and wood cheap early, electricity cheap
    but never free at first, gasoline dear until mass production, oil dear after 1970)."""
    y = int(year)
    if resource == 'Coal':
        return 0.8 if y < 1850 else 1.0 if y < 1900 else 1.2 if y < 1950 else 1.5
    if resource == 'Wood':
        return 0.7 if y < 1850 else 1.0 if y < 1900 else 1.3
    if resource == 'Oil':
        return 0.8 if y < 1900 else 1.0 if y < 1970 else 1.5
    if resource == 'Electricity':
        return 0.3 if y < 1880 else 0.7 if y < 1920 else 1.0 if y < 1950 else 1.2
    if resource == 'Gasoline':
        return 1.5 if y < 1900 else 1.2 if y < 1920 else 1.0 if y < 1970 else 1.3 if y < 2000 else 1.5
    if resource == 'Hydrogen':
        return 2.0 if y < 2030 else 1.5 if y < 2040 else 1.0   # (dear until it is made in quantity)
    return 1.0


def resource_prices_per_train_hour(year: int) -> dict:
    """{fuel: price of one train-hour} in ``year`` (inflation included)."""
    from inflation_utils import get_inflation_factor
    infl = get_inflation_factor(int(year), max_factor=FUEL_INFLATION_MAX_FACTOR)
    return {name: round(float(base) * resource_year_adjustment(name, year)
                        * float(RESOURCE_COST_MULTIPLIER) * infl, 4)
            for name, base in RESOURCE_BASE_PRICES.items()}


# On top of its fuel, every train-hour pays flat rates (1830 dollars, rising with inflation like
# fuel, max x20): the crew who run it, and the wear running puts on the vehicle and on the track
# or road. Every vehicle in service pays them, whatever it burns; vehicles in the yard pay nothing.
# (Cut to a third with the fuel prices: crew was $0.10, each upkeep $0.05; then doubled with them,
# then cut 15%, then raised 5% on 7 December 2026, then cut 20% that night; all cut 10% on
# 12 December 2026 with the other recurring costs.)
TRAIN_HOUR_FLAT_RATES = {
    'Crew': RECURRING_COST_LEVEL * 0.10 / 3 * 2 * 0.85 * 1.05 * 0.8 * 0.9 * 1.1 * 1.4 * 1.2 * 1.5 * 1.3 * 1.2 * 1.5 * 0.8,   # (running costs x4/5 later on 20 December 2026) (recurring costs x1.2, then x1.5, on 20 December 2026) (recurring costs x1.3 on 18 December 2026) (recurring costs x1.5 on 16 December 2026) (operating costs raised 10% on 13 December 2026, then all recurring costs 40% and 20%)
    'Vehicle upkeep': RECURRING_COST_LEVEL * 0.05 / 3 * 2 * 0.85 * 1.05 * 0.8 * 1.1 * 0.9 * 1.1 * 1.4 * 1.2 * 1.5 * 1.3 * 1.2 * 1.5 * 0.8,   # (running costs x4/5 later on 20 December 2026) (recurring costs x1.2, then x1.5, on 20 December 2026) (recurring costs x1.3 on 18 December 2026) (recurring costs x1.5 on 16 December 2026) (upkeep raised 10% on 11 December 2026; recurring costs 40% and 20% on 13 December 2026)
    'Track upkeep': RECURRING_COST_LEVEL * 0.05 / 3 * 2 * 0.85 * 1.05 * 0.8 * 1.1 * 0.9 * 1.1 * 1.4 * 1.2 * 1.5 * 1.3 * 1.2 * 1.5 * 0.8,   # (running costs x4/5 later on 20 December 2026) (recurring costs x1.2, then x1.5, on 20 December 2026) (recurring costs x1.3 on 18 December 2026) (recurring costs x1.5 on 16 December 2026)
}


# Each car attached to a trainset adds this share of the trainset's train-hour price (fuel, crew
# and upkeep) to its running costs (16 December 2026).
RUNNING_COST_SHARE_PER_CAR = 0.05


def train_hour_flat_rates(year: int) -> dict:
    """{item: price of one train-hour} in ``year`` (inflation included)."""
    from inflation_utils import get_inflation_factor
    infl = get_inflation_factor(int(year), max_factor=RESOURCE_INFLATION_MAX_FACTOR)
    return {name: round(float(rate) * infl, 4) for name, rate in TRAIN_HOUR_FLAT_RATES.items()}


def train_hour_flat_rate(year: int) -> float:
    """All the flat rates of one train-hour in ``year`` (crew and upkeep, without fuel)."""
    return float(sum(train_hour_flat_rates(year).values()))


# Crowding: while a line's riders in a period fill at most CROWDING_COMFORT_LOAD of its seats,
# everyone who wants it rides. Above that, crowding puts riders off: the share who still ride
# falls steadily with how full the line is, to CROWDING_TAKE_AT_FULL on a full line. Riders and
# crowding settle together (the riders who ride make the crowd), so revenue grows less than in
# step with demand on a busy line, and adding service brings back the riders the crowd put off.
CROWDING_COMFORT_LOAD = 0.6
CROWDING_TAKE_AT_FULL = 0.4


def crowding_take(wanted_load):
    """Share of the riders who want a line who still ride once crowding settles. ``wanted_load``:
    seats those riders would fill / the line's seats (a number or a numpy array). The riders
    who ride then fill ``wanted_load x take`` of the seats (above 1: the line is full anyway)."""
    import numpy as np
    w = np.maximum(np.asarray(wanted_load, dtype=float), 0.0)
    t = float(CROWDING_COMFORT_LOAD)
    floor = float(CROWDING_TAKE_AT_FULL)
    slope = (1.0 - floor) / max(1e-9, 1.0 - t)
    # take = 1 - slope x (load - t) with load = w x take, solved for load:
    load = np.minimum(1.0, w * (1.0 + slope * t) / (1.0 + slope * w))
    take = np.where(w > t, 1.0 - slope * (load - t), 1.0)
    take = np.clip(take, floor, 1.0)
    return float(take) if np.ndim(take) == 0 else take
# Rider counts shown to players are the simulated riders times this (1: shown as simulated, with
# no extra scaling).
RIDERSHIP_DISPLAY_MULTIPLIER = 1
# The property tax rises with inflation and, on top of that, this much more each year
# (compounded from the start of the timeline).
TAX_EXTRA_GROWTH_PER_YEAR = 0.005
# The property tax is this many times its base rates (tripled, 3/4, then x1.5).
TAX_MULTIPLIER = 3.375
# Income tax: a share of the year's line profit (positive profit only), before the National
# Congress's tax multipliers, laws and lobbying (only part of it before INCOME_TAX_FULL_YEAR, below).
# The rate depends on how the National Congress stands toward the company: INCOME_TAX_FULL_RATE_
# FAVORED with every seat's influence for it, INCOME_TAX_FULL_RATE_UNFAVORED with all against it,
# in proportion between. The government's other tax multipliers and tax bills do not apply to it.
INCOME_TAX_FULL_RATE_FAVORED = 0.25
INCOME_TAX_FULL_RATE_UNFAVORED = 0.40
# Income tax is tiered: each slice of the year's profit is taxed at its own share of the rate
# above (marginal brackets, like a graduated income tax). The bracket edges are in 1830 dollars
# and rise with inflation (the same inflation as the property tax, without their extra
# yearly growth), so the tiers mean the same real income every year. Each entry is (profit from,
# in 1830 dollars; share of the rate), lowest first. No slice is taxed above
# INCOME_TAX_MAX_MARGINAL_RATE.
INCOME_TAX_BRACKETS = (
    (0, 0.0),          # the first $1,000 is free
    (1000, 0.1),       # $1,000-$2,500 at a tenth of the rate
    (2500, 0.25),      # $2,500-$5,000 at a quarter of the rate
    (5000, 0.5),       # $5,000-$25,000 at half the rate
    (25000, 1.0),      # $25,000-$100,000 at the rate
    (100000, 1.5),     # $100,000-$500,000 at 1.5x the rate
    (500000, 2.0),     # over $500,000 at twice the rate
)
INCOME_TAX_MAX_MARGINAL_RATE = 0.50   # (75% until 20 December 2026)
# Early years pay only part of the income tax and the property tax: every income tax tier's rate,
# and the property tax, is INCOME_TAX_EARLY_SHARE of itself in INCOME_TAX_RAMP_START_YEAR, rising
# evenly to the full amount in INCOME_TAX_FULL_YEAR.
INCOME_TAX_EARLY_SHARE = 0.25
INCOME_TAX_RAMP_START_YEAR = 1830
INCOME_TAX_FULL_YEAR = 1850
# The tier edges also move with the National Congress's stance toward the company: times
# INCOME_TAX_BRACKET_SCALE_FAVORED with every seat's influence for it (its money reaches the
# higher tiers later), times INCOME_TAX_BRACKET_SCALE_UNFAVORED with all against it (sooner),
# in proportion between on a log scale (x1 when the influence is even, or with no government).
INCOME_TAX_BRACKET_SCALE_FAVORED = 2.0
INCOME_TAX_BRACKET_SCALE_UNFAVORED = 0.5
# A tax audit raises all of a company's taxes by TAX_AUDIT_INCREASE for TAX_AUDIT_YEARS years;
# a company already being audited cannot get another. Each lawyer it employs takes
# TAX_AUDIT_REDUCTION_PER_LAWYER off the increase, down to TAX_AUDIT_MIN_INCREASE.
TAX_AUDIT_INCREASE = 0.10
TAX_AUDIT_YEARS = 5
TAX_AUDIT_REDUCTION_PER_LAWYER = 0.005
TAX_AUDIT_MIN_INCREASE = 0.05
# Track over land costs less where few people live: at least this share of the normal price
# in empty country, rising to full price at the map's busiest places (the top
# TRACK_COST_FULL_PRICE_TOP_FRACTION of populated cells).
TRACK_COST_MIN_POPULATION_FACTOR = 0.5
# Ground-level track (train lines, anywhere on land): its price is a factor of what track on a
# street costs at the same place, rising with the population of the map cell when it is built:
# 0.5 in empty country, 0.6 at 200 people, about 2 at 2,000 and 20 at 20,000 (and on upwards).
GROUND_COST_BASE_FACTOR = 0.5
GROUND_COST_REFERENCE_POPULATION = 200
GROUND_COST_REFERENCE_INCREASE = 0.1
GROUND_COST_POPULATION_EXPONENT = 1.145
# Each street that ground-level track crosses when it is built, in 1830 dollars (inflated): once,
# and in upkeep every year. Streets built across it later cost nothing.
GROUND_STREET_CROSSING_COST = 500
# A train line's own bridge (above ground) or tunnel (underground) across open water costs this many times
# the usual price, and its track this many times the usual upkeep. Not ferries, nor streets' bridges and tunnels.
WATER_CROSSING_COST_FACTOR = 5.0
WATER_CROSSING_UPKEEP_FACTOR = 9.0   # (5 until 28 December 2026: the increase over usual track was doubled)
GROUND_STREET_CROSSING_UPKEEP_PER_YEAR = LINE_UPKEEP_LEVEL * LEVEL_UPKEEP_FACTOR['ground'] * 50
# The upkeep of ground-level track is the same factor (ground_cost_factor) of what track on a street
# costs to maintain, by the people who lived there when it was built, however the place grows since.


def ground_cost_factor(population: float) -> float:
    """Price of ground-level track where this many people live, as a factor of the street price."""
    return GROUND_COST_BASE_FACTOR + GROUND_COST_REFERENCE_INCREASE * (
        max(0.0, float(population)) / GROUND_COST_REFERENCE_POPULATION) ** GROUND_COST_POPULATION_EXPONENT


# Price of elevated and underground track as a factor of the street price; stations there cost as many times more.
TRACK_LEVEL_COST_FACTOR = {'street': 1.0, 'above_ground': 1.5, 'underground': 2.0}


def track_level_cost_factor(level: str, population: float = 0) -> float:
    """Price of track or a station at this level as a factor of the street price (ground level: by the people there)."""
    return ground_cost_factor(population) if level == 'ground' else TRACK_LEVEL_COST_FACTOR.get(level, 1.0)


TRACK_COST_FULL_PRICE_TOP_FRACTION = 0.10
# Ferry route cost per grid unit of length (before the line-cost and construction multipliers).
# One fifth of the original 32 (40 x 0.8): ferries need no track, only landings.
FERRY_LENGTH_COST_PER_UNIT = 32.0 / 5

# Schedule / traversal physics. Stopping time: seconds a vehicle stands at each station, by its kind
# (Vehicle.stopping_kind) and model: (shortest, longest, what sets it, where that gives the shortest, the longest),
# evenly in between. A vehicle may have its own instead (Vehicle.stopping_time). Terminal turnaround: per round trip.
STOPPING_TIME_SECONDS = {
    'bus': (10, 20, 'capacity', 8, 125),              # buses and coaches: more riders, longer
    'light_rail': (20, 30, 'capacity', 30, 250),      # horsecars, trolleys and LRVs
    'multiple_unit': (30, 45, 'top_speed', 45, 100),  # EMUs, DMUs, subway cars...: fast commuter cars have fewer doors
    'heavy_rail': (60, 90, 'max_cars', 3, 12),        # trains pulled by a locomotive: the longer they can be
    'ferry': (180, 300, 'capacity', 50, 1000),        # boats: docking, unloading, loading
}


def model_stopping_time(kind: str, vehicle=None) -> float:
    """Seconds a vehicle of this kind and model stands at each station (model not known: halfway)."""
    shortest, longest, attribute, low, high = STOPPING_TIME_SECONDS[kind]
    value = getattr(vehicle, attribute, None)
    place = 0.5 if value is None else min(1.0, max(0.0, (float(value) - low) / (high - low)))
    return float(round(shortest + (longest - shortest) * place))


TERMINAL_TURNAROUND_MINUTES = 4.0
# Stations slow trains (not buses or ferries): between them a train cruises at up to this many times its average
# speed (never above its top speed), and slowing down for each stop and starting again costs it as much time as makes
# it run at its average speed where stops are this far apart. Fewer stops: faster. Horsecars, trolleys and LRVs, small
# and quick to start, lose less at each stop.
TRAIN_CRUISE_FACTOR = 1.4
TRAIN_AVERAGE_SPEED_STOP_MILES = 0.75
STREET_CAR_AVERAGE_SPEED_STOP_MILES = 0.25
# Street-level track slows trains: among carts, people and street corners they cruise at only this share of the speed
# they reach on ground-level, elevated or underground track. Horsecars, trolleys and LRVs are made for the street.
TRAIN_STREET_SPEED_FACTOR = 0.75
STREET_CAR_STREET_SPEED_FACTOR = 0.9
# A pace: (cruising speed as a factor of the average speed, miles at the average speed that each stop costs,
# hours it stands at each stop).
STEADY_PACE = (1.0, 0.0, model_stopping_time('bus') / 3600.0)      # buses
FERRY_PACE = (1.0, 0.0, model_stopping_time('ferry') / 3600.0)


def steady_pace(vehicles, usual: tuple = STEADY_PACE) -> tuple:
    """The pace of a bus or ferry line with these vehicles: their average stopping time (none: the ``usual``)."""
    times = [v.stopping_time for v in vehicles or [] if hasattr(v, 'stopping_time')]
    return (1.0, 0.0, round(sum(times) / len(times) / 3600.0, 9)) if times else usual


def train_pace(average_mph: float = None, top_mph: float = None, street_car: bool = False,
               street_share: float = 0.0, stopping_time: float = None) -> tuple:
    """The pace of a train of these speeds and this ``stopping_time`` in seconds (not known: a usual one's) on a
    line with this share of its track at street level."""
    if stopping_time is None:
        stopping_time = model_stopping_time('light_rail' if street_car else 'heavy_rail')
    cruise = TRAIN_CRUISE_FACTOR
    if average_mph and top_mph:
        cruise = max(1.0, min(cruise, float(top_mph) / float(average_mph)))
    miles = STREET_CAR_AVERAGE_SPEED_STOP_MILES if street_car else TRAIN_AVERAGE_SPEED_STOP_MILES
    on_street = STREET_CAR_STREET_SPEED_FACTOR if street_car else TRAIN_STREET_SPEED_FACTOR
    slower = 1.0 - street_share + street_share / on_street      # (times as long between the stops)
    return cruise / slower, miles * (1.0 - 1.0 / cruise), stopping_time / 3600.0


def running_hours(miles, stops, average_mph: float, pace: tuple = STEADY_PACE):
    """Hours a vehicle takes over ``miles`` in which it stops ``stops`` times (numbers or arrays), without the time
    it stands there (``pace[2]`` at each). ``pace``: its line's Line.running_pace."""
    return (miles / pace[0] + stops * pace[1]) / average_mph


def running_speed(miles: float, stops: int, average_mph: float, pace: tuple = STEADY_PACE) -> float:
    """How fast (mph) it gets along between its stations then, on average."""
    return miles / running_hours(miles, stops, average_mph, pace) if miles > 0 and average_mph else average_mph
# Each busway carries up to this many buses/hour, a street BUS_STREET_CAPACITY_PER_HOUR (rail lines have no track limit: trains pass).
TRACK_CAPACITY_TRAINS_PER_HOUR_BASE = 30.0
BUS_STREET_CAPACITY_PER_HOUR = 15.0
# Minimum schedule frequency step (0.25/hr = one train every 4 hours).
SCHEDULE_FREQUENCY_STEP = 0.25

HOURS_PER_YEAR = 8760
SCHEDULE_PERIODS = ('peak', 'off_peak', 'night')
# The timetable period of each hour of a weekday (hour 0 = midnight to 1 am): night 0-5, the
# morning rush 6-10 and the evening rush 15-20 are the peak, the rest of the day off-peak. On
# weekend days the night keeps its hours and the rest of the day is off-peak.
HOUR_PERIODS = (('night',) * 5 + ('off_peak',) + ('peak',) * 4 + ('off_peak',) * 5
                + ('peak',) * 5 + ('off_peak',) * 4)
WEEKEND_HOUR_PERIODS = tuple('night' if p == 'night' else 'off_peak' for p in HOUR_PERIODS)
# Share of the calendar year each timetable period represents (its hours of the day; sums to 1).
SCHEDULE_PERIOD_YEAR_FRACTIONS = {p: HOUR_PERIODS.count(p) / 24.0 for p in SCHEDULE_PERIODS}

# Trips, hour by hour. Each commuter (TRIP_MAKING_SHARE_BY_YEAR of the population) goes to work
# in the morning rush and comes home in the evening rush every workday: COMMUTE_OUT_HOURS and
# COMMUTE_HOME_HOURS give the share of those trips in each hour. On top of that everyone's other
# trips (errands, visits, going out) come at OTHER_TRIPS_PER_COMMUTER_HOUR trips an hour per
# commuter in each period (the same at the weekend, WEEKEND_OTHER_TRIPS_PER_COMMUTER_HOUR, with
# no commute). The ridership is worked out for each of these hours (ridership_matrix), so the
# rush hours fill trains that are half empty at midday.
COMMUTE_OUT_HOURS = {6: 0.15, 7: 0.35, 8: 0.35, 9: 0.15}
COMMUTE_HOME_HOURS = {15: 0.10, 16: 0.20, 17: 0.35, 18: 0.25, 19: 0.10}
OTHER_TRIPS_PER_COMMUTER_HOUR = {'peak': 0.026, 'off_peak': 0.026, 'night': 0.0043}
WEEKEND_OTHER_TRIPS_PER_COMMUTER_HOUR = {'off_peak': 0.0217, 'night': 0.0043}
# Special locations (airports, landmark offices, the navy yard, amusement parks): everyone counted
# there travels in and home again EVERY day of the year, whatever share of the city commutes, from
# homes all over the map in proportion to their people, at the commute's hours. A stadium's crowd
# comes only on its event days (EVENT_DAYS_PER_YEAR, workday evenings), at these hours.
EVENT_DAYS_PER_YEAR = 5
EVENT_OUT_HOURS = {17: 0.35, 18: 0.45, 19: 0.20}
EVENT_HOME_HOURS = {21: 0.25, 22: 0.50, 23: 0.25}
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


def period_hours_per_day(period: str, weekend: bool = False) -> float:
    """Hours a day of a timetable period (HOUR_PERIODS; weekends WEEKEND_HOUR_PERIODS)."""
    return float((WEEKEND_HOUR_PERIODS if weekend else HOUR_PERIODS).count(period))


def daily_trips_by_hour(commuters: float, weekend: bool = False) -> list:
    """Trips in each hour of one day (24 numbers): the commute out and home on workdays, and
    everyone's other trips at their hourly rates."""
    commuters = float(commuters)
    if weekend:
        return [commuters * WEEKEND_OTHER_TRIPS_PER_COMMUTER_HOUR.get(p, 0.0) for p in WEEKEND_HOUR_PERIODS]
    return [commuters * (OTHER_TRIPS_PER_COMMUTER_HOUR.get(p, 0.0) + COMMUTE_OUT_HOURS.get(h, 0.0)
                         + COMMUTE_HOME_HOURS.get(h, 0.0))
            for h, p in enumerate(HOUR_PERIODS)]


def special_trip_hours(event: bool) -> dict:
    """{hour: trips} a day of each person at a special location: there and home again (2 in all)."""
    out, home = (EVENT_OUT_HOURS, EVENT_HOME_HOURS) if event else (COMMUTE_OUT_HOURS, COMMUTE_HOME_HOURS)
    return {h: out.get(h, 0.0) + home.get(h, 0.0) for h in sorted({*out, *home})}


def special_trips_by_period(year: int, event_days: int = 0) -> dict:
    """Trips a year in each timetable period of each person at a special location visited every day,
    or on ``event_days`` days."""
    out = {p: 0.0 for p in SCHEDULE_PERIODS}
    workdays, weekend_days = workdays_per_year(year)
    for h, trips in special_trip_hours(bool(event_days)).items():
        if event_days:
            out[HOUR_PERIODS[h]] += trips * event_days
        else:
            out[HOUR_PERIODS[h]] += trips * workdays
            out[WEEKEND_HOUR_PERIODS[h]] += trips * weekend_days
    return out


def yearly_hour_slots(commuters: float, year: int = None) -> list:
    """Every hour of the year, as the distinct hours of a day it repeats: [(weekend, hour,
    period, trips a year in that hour of the day)], 24 workday hours (x the year's workdays) then
    24 weekend hours (x its weekend days; none before the Worker Protection Act)."""
    workdays, weekend_days = workdays_per_year(year)
    out = []
    for weekend, days, periods in ((False, workdays, HOUR_PERIODS), (True, weekend_days, WEEKEND_HOUR_PERIODS)):
        for h, trips in enumerate(daily_trips_by_hour(commuters, weekend)):
            out.append((weekend, h, periods[h], trips * days))
    return out


def annual_trips_by_period(peak_commuters: float, year: int = None) -> dict:
    """Trips a year in each timetable period: every hour of the year (yearly_hour_slots) added up
    by its period."""
    return {p: float(peak_commuters) * trips for p, trips in _trips_by_period_each(None if year is None else int(year))}


@functools.lru_cache(maxsize=1024)
def _trips_by_period_each(year) -> tuple:
    """annual_trips_by_period of one commuter, remembered (AI turns ask tens of thousands of times)."""
    out = {p: 0.0 for p in SCHEDULE_PERIODS}
    for _weekend, _h, period, trips in yearly_hour_slots(1.0, year):
        out[period] += trips
    return tuple(out.items())


def annual_trips_per_traveler(year: int = None) -> float:
    """Trips a year for each commuter (to work and home every workday, plus the other trips):
    about 918 before the Worker Protection Act, then about 700."""
    return sum(annual_trips_by_period(1.0, year).values())


# Capacity: in every period (peak, off-peak, night) a line carries at most its trips in that period
# x seats per trip; each rider takes one seat (this multiplier). Riders a full line turns away at
# the peak try another route; off-peak and night they walk or take a taxi.
RIDERSHIP_CAPACITY_RIDER_MULTIPLIER = 1.0
CAPACITY_PERIOD = 'peak'


# Riders on longer lines accept higher fares: up to LONG_DISTANCE_FARE_MAX_MULTIPLIER times the
# year's fare cap on a line of LONG_DISTANCE_FARE_FULL_MILES or more, rising evenly from 1x at
# LONG_DISTANCE_FARE_START_MILES.
LONG_DISTANCE_FARE_MAX_MULTIPLIER = 1.5   # (3x until 28 December 2026)
LONG_DISTANCE_FARE_START_MILES = 3.0
LONG_DISTANCE_FARE_FULL_MILES = 20.0


def long_distance_fare_multiplier(route_miles: float) -> float:
    """How many times the year's fare cap riders accept on a line this long (1x to 1.5x)."""
    miles = float(route_miles or 0.0)
    span = max(1e-6, LONG_DISTANCE_FARE_FULL_MILES - LONG_DISTANCE_FARE_START_MILES)
    share = max(0.0, min(1.0, (miles - LONG_DISTANCE_FARE_START_MILES) / span))
    return 1.0 + (LONG_DISTANCE_FARE_MAX_MULTIPLIER - 1.0) * share


# Riders pay more to travel faster: the average speed of the vehicle they ride (a train: with the time its
# stops cost it, running_speed; a bus: in the traffic of the
# streets it runs on at that time of day, BUS_TRAFFIC_BY_PERIOD) multiplies the fare they accept, evenly from 1x at SPEED_FARE_START_MPH (a horse car or omnibus) to
# SPEED_FARE_MAX_MULTIPLIER at SPEED_FARE_FULL_MPH or more (an electric express).
SPEED_FARE_MAX_MULTIPLIER = 1.5
SPEED_FARE_START_MPH = 10.0
SPEED_FARE_FULL_MPH = 50.0


def speed_fare_multiplier(mph) -> float:
    """How many times the year's fare cap riders accept on a vehicle this fast (1x to 1.5x; 1x when
    the speed is not known)."""
    span = max(1e-6, SPEED_FARE_FULL_MPH - SPEED_FARE_START_MPH)
    share = max(0.0, min(1.0, (float(mph or 0.0) - SPEED_FARE_START_MPH) / span))
    return 1.0 + (SPEED_FARE_MAX_MULTIPLIER - 1.0) * share


# Riders pay more for a better line: a line's quality (1 to LINE_QUALITY_FARE_MAX, from its
# maintenance workers and rolling stock) multiplies the fare they accept by
# 1 + QUALITY_FARE_BONUS_PER_POINT x (quality - 1): 1x at quality 1, 1.1x at quality 3.
QUALITY_FARE_BONUS_PER_POINT = 0.05   # (0.2 until 28 December 2026)
LINE_QUALITY_FARE_MAX = 3.0


# Riders hold to the most they accept (Operations.get_line_max_acceptable_fare): above it they leave
# the line, evenly until none ride at this share more. (They stayed, paying the limit, until 28 December 2026.)
FARE_REFUSAL_OVER_LIMIT = 0.5


def fare_acceptance(fare: float, limit: float) -> float:
    """The share of a line's riders who put up with its fare: 1 up to ``limit`` (rounded up to a
    whole cent, as fares are), 0 from FARE_REFUSAL_OVER_LIMIT more."""
    import math
    limit = math.ceil(float(limit) * 100.0 - 1e-6) / 100.0
    if limit <= 0 or float(fare) <= limit + 1e-9:
        return 1.0
    return max(0.0, 1.0 - (float(fare) / limit - 1.0) / FARE_REFUSAL_OVER_LIMIT)


def quality_fare_multiplier(quality: float) -> float:
    """How many times the year's fare riders accept on a line of this quality (1x to 1.1x)."""
    try:
        q = float(quality if quality is not None else 1.0)
    except (TypeError, ValueError):
        q = 1.0
    q = max(1.0, min(LINE_QUALITY_FARE_MAX, q))
    return 1.0 + QUALITY_FARE_BONUS_PER_POINT * (q - 1.0)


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
    return _period_shares(None if year is None else int(year)).get(period, 0.0)


@functools.lru_cache(maxsize=1024)
def _period_shares(year) -> dict:
    trips = annual_trips_by_period(1.0, year)
    total = sum(trips.values())
    return {p: (t / total if total > 0 else 0.0) for p, t in trips.items()}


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
# AIs cutting a losing timetable never go below this many trains an hour at the peak (riders do
# not wait hours for a train; cutting further only loses them).
AI_MIN_PEAK_FREQUENCY = 1.0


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
# AI route planning only (no building rule): AI train routes avoid corners sharper than this
# (degrees of heading change at a vertex).
MAX_TRAIN_ROUTE_TURN_DEGREES = 105
# Ignore OSM micro-vertices shorter than this when checking turn angles.
ROUTE_TURN_CHECK_MIN_SEGMENT_GRID = 0.025

# Ferry stations may be placed in water (no others): they must be within this distance of land (meters).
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
OFF_STREET_MAINTENANCE_COST_BONUS_PER_FRACTION = 0.5  # (was 1.0: where a line runs matters less)
# Bus and ferry lines pay no line (track) upkeep: buses use public streets and boats use open
# water. A bus line pays only for its off-street stretches, at the railroad rate. Their vehicles
# are charged their own maintenance, and each stop or terminal a yearly upkeep (before
# inflation): bus stops are cheap, ferry terminals (piers) expensive.
# A stop that serves only bus lines costs this share of a station to build.
BUS_STOP_COST_FRACTION = 0.25
BUS_STOP_MAINTENANCE_PER_YEAR = LINE_UPKEEP_LEVEL * RECURRING_COST_LEVEL * 10 * 0.85 * 1.2 * 0.9 * 1.1 * 0.9 * 1.1 * 1.4 * 1.2 * 1.5 * 1.3 * 1.5 * 1.2 * 1.5   # (recurring costs x1.2, then x1.5, on 20 December 2026) (station upkeep x1.5 on 20 December 2026) (recurring costs x1.3 on 18 December 2026) (recurring costs x1.5 on 16 December 2026) (then 20% more on 13 December 2026) (cut 15% from 10, raised 20%, cut 10%, raised 10%, cut 10% on 12 December 2026, raised 10% on 13 December 2026, then 40%)
FERRY_TERMINAL_MAINTENANCE_PER_YEAR = LINE_UPKEEP_LEVEL * RECURRING_COST_LEVEL * 400 * 0.85 * 1.2 * 0.9 * 1.1 * 0.9 * 1.1 * 1.4 * 1.2 * 1.5 * 1.3 * 1.5 * 1.2 * 1.5   # (recurring costs x1.2, then x1.5, on 20 December 2026) (station upkeep x1.5 on 20 December 2026) (recurring costs x1.3 on 18 December 2026) (recurring costs x1.5 on 16 December 2026) (then 20% more on 13 December 2026) (cut 15% from 400, raised 20%, cut 10%, raised 10%, cut 10% on 12 December 2026, raised 10% on 13 December 2026, then 40%)
# Yearly upkeep of each station of a railroad line (1830 money, rising with inflation like bus stops
# and ferry terminals). Until 20 December 2026 railroad stations had no upkeep of their own.
RAIL_STATION_MAINTENANCE_PER_YEAR = LINE_UPKEEP_LEVEL * RECURRING_COST_LEVEL * 200 * 1.2 * 1.5   # (recurring costs x1.2, then x1.5, on 20 December 2026)
# Heavier trains wear the track a little more: a railroad line's yearly upkeep also has this many
# dollars (1830 money, rising with inflation) per ton of its trains' average weight, per grid unit
# of its route. Weights are estimated in vehicle.estimated_weight_tons (added 20 December 2026).
RAIL_TRACK_WEAR_PER_TON_PER_UNIT = LINE_UPKEEP_LEVEL * RECURRING_COST_LEVEL * 0.03 * 1.2 * 1.5   # (recurring costs x1.2, then x1.5, on 20 December 2026)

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


# AI ferry building: up to AI_FERRY_CANDIDATES crossings of each kind are weighed (from the main
# terminal, between the busiest shores, a random sample), and the one expected to earn the most is
# built; one that would lose money is not. Routes starting within AI_FERRY_MAIN_TERMINAL_RADIUS_GRID
# of the company's main terminal (its first line's busier end) count a quarter more. The expected
# cost is one boat running AI_FERRY_EXPECTED_SERVICE_HOURS a year plus the two terminals.
AI_FERRY_CANDIDATES = 30
AI_FERRY_RIVER_CROSSINGS = 14          # straight over the water between busy places: weighed first
AI_FERRY_MIN_CASH = 12000              # (1830 dollars) for its two terminals, its boat and a first thin year
AI_FERRY_LOOKAHEAD_YEARS = 3           # judged by the riders and fares of this many years on
AI_FERRY_MAIN_TERMINAL_RADIUS_GRID = 1.5
AI_FERRY_EXPECTED_SERVICE_HOURS = 4500
# The same for a planned train or bus line (Operations.estimate_planned_line_yearly_costs).
AI_LINE_EXPECTED_SERVICE_HOURS = 4500
# AI companies judge a planned line by what it should earn this many years on: it takes a while to
# build, and fares and travel grow.
AI_PROFIT_LOOKAHEAD_YEARS = 4
# (a new company, AI_EARLY_EXPANSION_YEARS, builds for the riders and fares of later years)
AI_EARLY_PROFIT_LOOKAHEAD_YEARS = 5
# They judge it with one vehicle; a company that made money last year and can pay for the vehicles
# also with these many (their engineers, running, upkeep and price counted), as frequent service
# brings many more riders.
AI_PLANNED_FLEETS = (3, 6)
# A company in its first years, or whose lines all lose money, judges a railway with these many trains
# too (a bus line with AI_PLANNED_FLEETS): with a single one so few wait for it that none would ever seem
# to pay. It also counts on the places its line serves growing several times as fast as the rest
# (growth_bonus.STATION_GROWTH_RATIO): up to AI_RIDER_GROWTH_MOST more riders in time, 63% of that after
# AI_RIDER_GROWTH_YEARS years. (Measured in games on the large metro map, 28 December 2026: the people
# near new lines x1.5 after 2 years, x1.8 after 5, x2.2 after 10, and fares 2-5 times those of the same people.
# Checked again 29 December 2026, when growth came to depend on where lines take people (travel_access): the same.)
AI_OPENING_FLEETS = (2, 3, 4)
AI_OPENING_FLEET_YEARS_HELD = 2   # (it keeps the money to run them this long besides)
AI_RIDER_GROWTH_MOST = 1.8
AI_RIDER_GROWTH_YEARS = 4.0
# Its weak lines (too few vehicles to be worth waiting for) are looked at again every so many years, by
# what they should earn AI_EARLY_NEAR_YEARS years on with a proper fleet.
AI_WEAK_LINE_CHECK_YEARS = 2
# A first line may lose, over its first AI_OPENER_LOSS_YEARS years, this share of the money left after building it.
AI_OPENER_LOSS_YEARS = 5
AI_OPENER_LOSS_MAX_MONEY_SHARE = 0.6
# A line whose fares do not pay even this share of its costs after its rescue years is closed though it
# is the company's last, while the money left (1830 dollars, inflated) is enough to start again.
AI_HOPELESS_LINE_SHARE = 0.25
AI_HOPELESS_LINE_MIN_CASH = 25000
# An AI company looks every AI_EXPRESS_CHECK_YEARS years at whether an express version (a duplicate
# line stopping at about every AI_EXPRESS_STOP_EVERYth station) of a paying line with at least
# AI_EXPRESS_MIN_STATIONS stations would pay: the fares it adds, less those its other lines lose to it,
# must beat its costs by AI_EXPRESS_MARGIN. It is judged with AI_EXPRESS_VEHICLES new vehicles, and
# with AI_EXPRESS_MOVED_SHARES of the line's own vehicles moved to it.
AI_EXPRESS_CHECK_YEARS = 3
AI_EXPRESS_STOP_EVERY = 3
AI_EXPRESS_MIN_STATIONS = 6
AI_EXPRESS_MARGIN = 1.2
AI_EXPRESS_VEHICLES = (2, 4)
AI_EXPRESS_MOVED_SHARES = (0.33, 0.5)
# An AI company hires maintenance workers for a line while the extra fares each should bring
# (better quality: more riders, who also accept a higher fare) repay the hiring price within this
# many years, keeping AI_MAINTENANCE_CASH_RESERVE (1830 dollars, inflated) in hand.
AI_MAINTENANCE_PAYBACK_YEARS = 3
AI_MAINTENANCE_CASH_RESERVE = 5000
# New engineers for hire a year (between these, before the worker replenishment setting) at the
# starting population; the number grows with the population (Game.population_growth_since_start).
ENGINEERS_NEW_PER_YEAR = (4, 10)
# Construction workers: for hire per company at the start, and new ones a year (as for engineers:
# more as the population grows). Every company needs them to build anything at all, so each year
# starts with at least CONSTRUCTION_WORKERS_LEFT_PER_COMPANY for hire per company still playing, and
# an AI company leaves that many for every other company that has not hired as many yet (the AIs
# play their first turn before a person can hire, and used to take them all).
CONSTRUCTION_WORKERS_START_PER_COMPANY = 10
CONSTRUCTION_WORKERS_NEW_PER_YEAR = (1, 3)
CONSTRUCTION_WORKERS_LEFT_PER_COMPANY = 4
# Maintenance workers likewise (at the start: MARKETPLACE_MAINTENANCE_WORKERS_PER_PLAYER): each year
# starts with enough for hire to bring every company still playing up to
# MAINTENANCE_WORKERS_LEFT_PER_COMPANY, and AI companies leave those for the others.
MAINTENANCE_WORKERS_NEW_PER_YEAR = (4, 10)
MAINTENANCE_WORKERS_LEFT_PER_COMPANY = 10
# An AI company hires enough construction workers to finish the lines it builds in about this many
# years, at most so many at a time.
AI_LINE_BUILD_YEARS = 1.0
AI_LINE_BUILD_CREW_MAX = 30
# AI companies check their estimates of planned lines against what running lines really earn (every
# company's lines of that kind, up to AI_EXPERIENCE_LINES of them): the estimates are corrected by
# real / estimated fares of a line a little below the middle, less a margin, within these limits.
AI_EXPERIENCE_LINES = 5
AI_EXPERIENCE_MARGIN = 0.9
AI_EXPERIENCE_LIMITS = (0.7, 2.0)
AI_PLANNED_MAINTENANCE_WORKERS = 3   # (what its estimates for a line not yet built count on)
# Lawfare (lawyers, law drafts, lawsuits and lobbies): the more an AI company earned last year, the
# larger the share of it that it spends on this in a year, from the first share at a small profit to
# the second at AI_LAWFARE_FULL_PROFIT (1830 dollars, inflated) or more. A company losing money spends nothing.
AI_LAWFARE_PROFIT_SHARES = (0.25, 0.60)
AI_LAWFARE_FULL_PROFIT = 100000
AI_LAWFARE_LAWYER_SHARE = 0.4    # (of that money: a year's pay of the lawyers it keeps)
AI_LAWFARE_MAX_LAWYERS = 12
AI_LAWFARE_MOST_LOBBIES = 4      # lobbies a turn at the full profit (1 at a small one)
AI_LAWFARE_MOST_LAWSUITS = 3     # lawsuits a turn at the full profit (none at a small one)
AI_LAWFARE_CASH_RESERVE = 10000  # (1830 dollars, inflated, kept in hand)
# Commuter rail companies join a city to a town outside it, best where the line can run a long way
# at ground level: a pair of places is worth 1 + AI_COMMUTER_OPEN_COUNTRY_BONUS x the share of the
# way between them with fewer than AI_COMMUTER_OPEN_POPULATION people a map cell. Ground level
# counts at AI_COMMUTER_GROUND_COST_SHARE of its cost when they choose between it and the street.
AI_COMMUTER_OPEN_COUNTRY_BONUS = 1.0
AI_COMMUTER_OPEN_POPULATION = 800
AI_COMMUTER_GROUND_COST_SHARE = 0.5
# Street-level track slows trains, so AI companies pay extra to keep a train line (not a horsecar, trolley or LRV
# line) off it, on ground-level or elevated track: they try to plan as if building on the street cost these times its
# price, the most eager first, and take the first plan whose extra price is at most this share of the money left after
# the line and its first two stations, and this many years of its losses if it makes any. Never with a loan.
AI_STREET_SHUN_FACTORS = (1.75, 1.4, 1.2)
AI_OFF_STREET_SPARE_MONEY_SHARE = 1 / 3
AI_OFF_STREET_LOSS_YEARS_HELD = 5
AI_COMMUTER_OUTER_TOWN_FRACTION = 0.20   # outer ends: from the most populous fifth of the places
# A company that builds commuter rail, runs a line and has AI_TRUNK_MIN_MONEY (1830 money, inflated)
# builds one long line joining the map's major population centres: the places with the most people
# within AI_TRUNK_CENTER_RADIUS_MILES, at least AI_TRUNK_CENTER_SHARE of the largest one's. It must earn its price back
# within AI_TRUNK_PAYBACK_YEARS. After a year when none could be built it waits AI_TRUNK_RETRY_YEARS.
AI_TRUNK_MIN_MONEY = 50000
AI_TRUNK_MIN_MILES = 15.0
AI_TRUNK_MAX_MILES = 60.0
AI_TRUNK_CENTERS = 12
AI_TRUNK_CENTER_RADIUS_MILES = 2.5
AI_TRUNK_CENTER_SPACING_MILES = 5.0
AI_TRUNK_CENTER_SHARE = 0.02
AI_TRUNK_MAX_DETOUR = 1.2          # centres on the way are joined too while the line stays this direct
AI_TRUNK_PAYBACK_YEARS = 40
AI_TRUNK_RETRY_YEARS = 3


# Lobbying an unaffiliated seat (a bankrupt company's, until the next election) takes this share of
# the money a seat held by a company or the anti-transit party needs for the same chance of success.
# (Anti-transit party seats were this cheap too until 20 December 2026.)
LOBBY_UNAFFILIATED_SEAT_POWER_FACTOR = 0.5

# Lobby cost (1830 dollars, times inflation): paying this for a seat lobby gives the high chance
# below, and it is the amount the lobby dialogs start at. Lobbies for bigger things cost more in
# proportion to their power (the tiebreaker or a permanent tax cut about 2.3-2.5x a seat).
# Both are pregame settings (lobby_cost, lobby_high_chance).
LOBBY_DEFAULT_COST = 5000
LOBBY_DEFAULT_HIGH_CHANCE = 0.90
# Paying up to twice the lobby cost raises the chance further, to at most this.
LOBBY_MAX_CHANCE = 0.95


# Riders between two places split between their options (walking or driving, and each line
# route): an option's weight is (1 - gap / this)^2, gap = how much worse its score (time, distance
# and fare) is than the best option's, as a share of the best's. 0.4: routes up to 40% worse still
# draw some riders (one 10% worse gets about 36% of them). 0: all riders take the best route.
RIDERSHIP_ROUTE_SPLIT_RANGE = 0.4   # (0.5 until 28 December 2026: slower routes kept more riders)

# What riders weigh when they choose: an hour of the trip counts RIDERSHIP_TIME_WEIGHT, a dollar
# RIDERSHIP_COST_WEIGHT / RIDERSHIP_COST_PER_HOUR_VALUE (an hour is worth about $17), and every
# mile travelled, by whatever means, RIDERSHIP_DISTANCE_MINUTES_PER_MILE more minutes, so roundabout
# routes and long walks to a station lose riders even where they are fast.
RIDERSHIP_TIME_WEIGHT = 1.0   # (0.7 until 28 December 2026)
RIDERSHIP_COST_WEIGHT = 0.3
RIDERSHIP_COST_PER_HOUR_VALUE = 5.0
RIDERSHIP_DISTANCE_MINUTES_PER_MILE = 1.0   # (distance did not count of itself until then)

# Waiting for a train feels longer than riding one: when riders choose between their options, each
# minute spent waiting for a line (and for the second line of a transfer) counts this many minutes
# of riding.
RIDERSHIP_WAIT_TIME_WEIGHT = 2.0

# Riders care more about a line's quality the longer they sit on it: the time riding a line counts
# as 1 + QUALITY_RIDE_TIME_WEIGHT x (QUALITY_RIDE_TIME_REFERENCE - quality) times as long when
# riders choose (quality 1.0: 1.1x, 1.5: as it is, 3.0: 0.7x). Walking counts the same way, at
# WALKING_QUALITY, whatever the line, and so does waiting (RIDERSHIP_WAIT_TIME_WEIGHT), so on a short trip quality matters little and on a long one it matters a lot.
QUALITY_RIDE_TIME_REFERENCE = 1.5
QUALITY_RIDE_TIME_WEIGHT = 0.2
WALKING_QUALITY = 0.8   # (worse than any line: 1.14x; the whole way or to and from stations. 1x until 1 January 2027)
# A line's quality before its maintenance workers and vehicles add to it.
TRAIN_LINE_BASE_QUALITY = 1.05
FERRY_LINE_BASE_QUALITY = 1.1
BUS_LINE_BASE_QUALITY = 1.0
# The quality of a line still being planned (a new train line's).
PLANNED_LINE_QUALITY = TRAIN_LINE_BASE_QUALITY


def quality_ride_time_factor(quality) -> float:
    """How long riding a line of ``quality`` feels, as a multiple of its real ride time."""
    return _quality_time_factor(min(3.0, max(1.0, float(quality if quality is not None else 1.0))))


def walking_time_factor() -> float:
    """How long walking feels, as a multiple of its real time."""
    return _quality_time_factor(WALKING_QUALITY)


def _quality_time_factor(quality: float) -> float:
    return max(0.1, 1.0 + float(QUALITY_RIDE_TIME_WEIGHT) * (float(QUALITY_RIDE_TIME_REFERENCE) - quality))


# Share of the population that commutes: each goes to work and comes home in a weekday's rush
# hours, and makes other trips through the day (daily_trips_by_hour). A commuter is
# taking a trip, not necessarily by transit: every trip chooses between walking or driving and the
# lines (ridership_matrix). Whole map (city and countryside), after big-city history:
# - 1830: the walking city; most workers lived within about half a mile of work, and a big city
#   had only about 100 omnibuses (plus the ferries) for its whole region.
# - 1860: about 43 transit rides a city resident a year, so a few percent of the region.
# - 1900: about 246 rides a city resident a year (horse cars, cable cars, elevated lines), the
#   region around the city far less.
# - 1930: the transit peak (over 400 rides a city resident a year in the 1920s).
# - 1960: workers about 36% of the population, about 1 in 6 walking or working at home; the rest
#   commute, by car or transit (cars compete with transit here).
# A smooth curve through these years; flat after the last.
# (24 December 2026: one curve that rises every year. Multipliers on top of it, 1.5x to 1844, half
# in 1850-1869 and three quarters in 1870-1889, had made it start at 2.25%, drop by half around
# 1850 and jump around 1870 and 1890. The second era (1850-1899) was then lowered by about a third.
# 29 December 2026: more commuters before 1900, to make the early game livelier: 1830 1.2% -> 1.8%,
# 1850 1.3% -> 2.2%, 1870 1.8% -> 3.2%, 1885 3.6% -> 5.5%; unchanged from 1900.)
TRIP_MAKING_SHARE_BY_YEAR = {
    1830: 0.018,
    1850: 0.022,
    1870: 0.032,
    1885: 0.055,
    1900: 0.10,
    1910: 0.135,   # (keeps 1900-1930 as it was)
    1930: 0.20,
    1960: 0.30,
}


# Taxis (horse cabs at first, motor cabs later): from 1870 every trip can also take a taxi,
# an option beside walking (and driving), like a line in the quadratic split
# (RIDERSHIP_ROUTE_SPLIT_RANGE). It goes door to door, much faster than walking, and is far more
# comfortable: its time counts 1 / TAXI_COMFORT as much as walking or riding a line. Its riders
# pay no company. Its fare is TAXI_BASE_FARE plus TAXI_FARE_PER_MILE (fixed, like the cost of driving,
# since the value of riders' time is fixed too) times TAXI_FARE_FACTOR, its speed that of the year
# (TAXI_SPEED_MPH_BY_YEAR: a straight line between the listed years, flat after the last).
# (Until 30 December 2026 there were stagecoaches and cabs from 1830.)
TAXI_COMFORT = 2.0
TAXI_BASE_FARE = 1.35      # ($1 and $4.65 a mile until 28 December 2026: raised with the value of riders' time)
TAXI_FARE_PER_MILE = 6.30
TAXI_FARE_FACTOR = 0.6
# There are not enough taxis for everyone: at most this share of all trips can go by taxi (the
# cabs on the streets that year). When more people want one, those who cannot get one choose
# between their other options (walking, driving, the lines) as they would without taxis. None until 1870.
TAXI_MAX_TRIP_SHARE_BY_YEAR = {1870: 0.0, 1880: 0.0575, 1910: 0.08, 1950: 0.10}
TAXI_SPEED_MPH_BY_YEAR = {1870: 9.0, 1910: 18.0}


# Cars (from CAR_FROM_YEAR): people who have one (CAR_OWNERS_SHARE_BY_YEAR of all travelers) can also
# drive. It works like walking, by its time and miles, at CAR_SPEED_MPH (faster as cars and roads
# improve), and costs only its gas (CAR_GAS_PER_MILE_BY_YEAR, dollars); both tables in a straight line
# between the listed years, flat after the last. (Until 29 December 2026 everybody could drive, for a high
# price a trip that stood for owning the car.) Everyone else chooses as if there were no cars. Cars slow each
# other down: where many people drive, driving is slower. Each place's car trips a day per square
# mile (from the share of its trips that drove, kept with CAR_CONGESTION_MEMORY of the year before)
# divide car speed there by 1 + (trips / CAR_CONGESTION_TRIPS_PER_SQ_MILE)^2, at most
# CAR_MAX_SLOWDOWN; a trip drives at the average slowdown of its two ends.
CAR_FROM_YEAR = 1900
# (cars a person in the United States: 8,000 cars in 1900, about 300,000 in 1909, 8 million in 1920)
CAR_OWNERS_SHARE_BY_YEAR = {1900: 0.0001, 1905: 0.001, 1910: 0.005, 1915: 0.025, 1920: 0.08, 1930: 0.19, 1940: 0.21,
                            1950: 0.27, 1960: 0.34, 1970: 0.43, 1980: 0.52, 2000: 0.60}
CAR_GAS_PER_MILE_BY_YEAR = {1900: 0.012, 1950: 0.018, 1970: 0.027, 1980: 0.08, 2000: 0.08, 2050: 0.15}
CAR_SPEED_MPH_BY_YEAR = {1900: 12.0, 1920: 22.0, 1950: 30.0, 1970: 35.0}
CAR_CONGESTION_TRIPS_PER_SQ_MILE = 100000.0   # (50,000, at most 6 times, until 29 December 2026)
CAR_MAX_SLOWDOWN = 4.0
CAR_CONGESTION_MEMORY = 0.5


# Taxis are held up as much as cars. Buses (without a busway) meet the traffic of the streets along their
# line: this share of the day's cars in each timetable period.
BUS_TRAFFIC_BY_PERIOD = {'peak': 1.0, 'off_peak': 0.5, 'night': 0.1}
# Separated busways (a bus line upgrade): lanes of their own, so no traffic, and up to
# TRACK_CAPACITY_TRAINS_PER_HOUR_BASE buses an hour. They can be built once there are cars.
BUSWAY_YEAR = CAR_FROM_YEAR


def average_by_trips(by_period: dict, year: int = None) -> float:
    """The average of a figure per timetable period, each period counting by its trips."""
    trips = annual_trips_by_period(1.0, year)
    return sum(trips[p] * float(by_period[p]) for p in trips) / max(1e-12, sum(trips.values()))


def car_owner_share(year: int) -> float:
    """The share of travelers who have a car to drive in ``year`` (0 before CAR_FROM_YEAR)."""
    return _by_year(CAR_OWNERS_SHARE_BY_YEAR, year) if int(year) >= CAR_FROM_YEAR else 0.0


def car_gas_per_mile(year: int) -> float:
    """What a mile's gas costs in ``year`` (dollars)."""
    return _by_year(CAR_GAS_PER_MILE_BY_YEAR, year)


def car_speed_mph(year: int) -> float:
    """Car speed on empty roads in ``year``."""
    return _by_year(CAR_SPEED_MPH_BY_YEAR, year)


def car_slowdown(car_trips_per_sq_mile: float) -> float:
    """How many times longer driving takes where this many car trips a day start per square mile."""
    d = max(0.0, float(car_trips_per_sq_mile or 0.0)) / float(CAR_CONGESTION_TRIPS_PER_SQ_MILE)
    return min(float(CAR_MAX_SLOWDOWN), 1.0 + d * d)


def _by_year(table: dict, year: int) -> float:
    years = sorted(table)
    y = float(year)
    if y <= years[0]:
        return float(table[years[0]])
    for a, b in zip(years, years[1:]):
        if y <= b:
            return float(table[a]) + (float(table[b]) - float(table[a])) * (y - a) / (b - a)
    return float(table[years[-1]])


def taxi_max_trip_share(year: int) -> float:
    """Most of the year's trips that can go by taxi (there are only so many cabs; 0: no taxis yet)."""
    return _by_year(TAXI_MAX_TRIP_SHARE_BY_YEAR, year)


def taxi_speed_mph(year: int) -> float:
    """Taxi speed in ``year`` (faster every year: better roads and cabs, then motor cabs)."""
    return _by_year(TAXI_SPEED_MPH_BY_YEAR, year)


# Early game boost: every simulated trip counts EARLY_RIDES_MULTIPLIER times (riders and fares)
# in EARLY_RIDES_START_YEAR, falling evenly to once in EARLY_RIDES_LAST_YEAR. 1.0: no boost
# (it was 2.0 to 1850, then 1.0; 3.0 fading out on 6 December 2026, then 1.0 again once the
# hour-by-hour simulation added the return commute).
EARLY_RIDES_MULTIPLIER = 1.0
EARLY_RIDES_START_YEAR = 1830
EARLY_RIDES_LAST_YEAR = 1850


def early_rides_multiplier(year: int) -> float:
    """How many times each simulated trip counts in ``year``: EARLY_RIDES_MULTIPLIER in
    EARLY_RIDES_START_YEAR (and before), falling evenly to 1 by EARLY_RIDES_LAST_YEAR."""
    boost = float(EARLY_RIDES_MULTIPLIER)
    start, last = int(EARLY_RIDES_START_YEAR), int(EARLY_RIDES_LAST_YEAR)
    y = int(year)
    if y >= last or boost == 1.0:
        return 1.0
    if y <= start or last <= start:
        return boost
    return boost + (1.0 - boost) * (y - start) / float(last - start)


def trip_making_share(year: int) -> float:
    """Share of the population that commutes (to work and home each workday, by whatever mode) in
    ``year``: a smooth curve through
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
# An AI's new line may run alongside existing lines for at most this share of its length
# (crossings and short shared stretches are fine; on 9 December 2026 any touch was refused, so
# crowded maps left late-joining companies with nowhere to build).
AI_ROUTE_MAX_SHARED_SHARE = 0.2
# A company playing to win that ends a turn with idle cash and no new line may share this much
# more of the next one with existing lines, for each such turn in a row (so it never sits idle).
AI_DRY_TURN_OVERLAP_STEP = 0.25
AI_EXTENSION_DIRECTION_LOOKBACK_GRID = 3.0


# AI line scoring ranks candidate pairs with a cheap population formula, then re-scores this many
# of the best with the trip matrix (the real ridership's), which decides among them.
AI_MATRIX_SHORTLIST = 12

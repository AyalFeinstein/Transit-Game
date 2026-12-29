"""Shared inflation calculation used across the game (taxes, lobby, damages, prices, etc.)."""
from money_format import fmt_money

DEFAULT_START_YEAR = 1830
DEFAULT_END_YEAR = 2050

# Game-level override: when set (by Game.inflation_max_factor), scales all max_factor values.
# E.g. 0.5 = half inflation (5x by 2050), 2.0 = double (20x by 2050). Default 1.0 = 10x.
_inflation_rate_multiplier = 1.0


def set_inflation_rate_multiplier(multiplier: float) -> None:
    """Set inflation rate multiplier for current game. 1.0 = default (10x by 2050)."""
    global _inflation_rate_multiplier
    _inflation_rate_multiplier = max(0.1, min(5.0, multiplier))


def clear_inflation_rate_multiplier() -> None:
    """Reset to default when game ends."""
    global _inflation_rate_multiplier
    _inflation_rate_multiplier = 1.0


def get_inflation_factor(
    year: int,
    start_year: int = DEFAULT_START_YEAR,
    end_year: int = DEFAULT_END_YEAR,
    min_factor: float = 1.0,
    max_factor: float = 10.0,
) -> float:
    """Single place for inflation: min_factor at start_year, compounding (the same percentage every
    year) to max_factor by end_year: about 1.05% a year for 10x in 220 years. (A straight line until 28 December 2026.)
    Clamped to [min_factor, max_factor]. Uses _inflation_rate_multiplier when set by game."""
    if end_year <= start_year:
        return min_factor
    effective_max = max_factor * _inflation_rate_multiplier
    if effective_max <= min_factor:
        return min_factor
    return _compounded(min_factor, effective_max, (year - start_year) / (end_year - start_year))


def _compounded(first: float, last: float, share: float) -> float:
    """From ``first`` (share 0) to ``last`` (share 1), growing by the same percentage all the way."""
    return first * (last / first) ** max(0.0, min(1.0, float(share)))


def inflate_economic_value(
    base_amount: float,
    year: int,
    *,
    start_year: int = DEFAULT_START_YEAR,
    end_year: int = DEFAULT_END_YEAR,
    max_factor: float = 10.0,
) -> int:
    """Scale a base-year dollar amount to nominal currency for ``year``."""
    factor = get_inflation_factor(
        int(year), start_year=start_year, end_year=end_year, max_factor=max_factor,
    )
    return max(1, int(round(float(base_amount) * factor)))


# The base fare riders accept at the start of the timeline (1830), and the ceiling it rises to
# by the end, by the same percentage every year (about 2.2%): 2.4 cents in 1840, 3.9 in 1860, 9 in 1900, 28
# in 1950, 90 in 2000. (In a straight line until 28 December 2026: 14 cents in 1840, 36 in 1860.) A line's own limit is this times its distance, speed and quality multipliers
# (game_presets.long_distance_fare_multiplier, game_presets.speed_fare_multiplier, game_presets.quality_fare_multiplier).
FARE_AT_START = 0.02   # (3 cents, rising to $3.50, until 24 December 2026)
FARE_CAP_AT_END = 2.50


def get_nominal_fare_cap(
    year: int,
    *,
    start_year: int = DEFAULT_START_YEAR,
    end_year: int = DEFAULT_END_YEAR,
    min_real_fare: float = FARE_AT_START,
    max_real_fare: float = FARE_CAP_AT_END,
    inflation_max_factor: float = 5.5,
) -> tuple[float, float]:
    """Nominal min/max acceptable base fare (FARE_AT_START, 2 cents, floor; ceiling rises from it
    to FARE_CAP_AT_END ($2.50) by end_year). A line's own limit multiplies the ceiling by its
    distance, speed and quality multipliers (Operations.get_line_max_acceptable_fare).

    Fares are not inflation-scaled — only player/AI fare changes move the charged amount.
    ``inflation_max_factor`` is accepted for API compatibility and ignored.
    """
    _ = inflation_max_factor
    if end_year <= start_year:
        return min_real_fare, max_real_fare
    return min_real_fare, _compounded(min_real_fare, max_real_fare,
                                      (float(year) - float(start_year)) / float(end_year - start_year))


FARE_QUARTER_DOLLARS = 0.01  # fares move in 1-cent steps (the name predates the change from 25 cents)


def round_fare_to_quarter(dollars: float) -> float:
    """Round a fare to the nearest fare step (FARE_QUARTER_DOLLARS, 1 cent)."""
    q = round(float(dollars) / FARE_QUARTER_DOLLARS)
    return round(q * FARE_QUARTER_DOLLARS, 2)


def format_fare_display(dollars: float) -> str:
    """Format a fare for UI labels ($0.05, $1.25, etc.)."""
    fare = round_fare_to_quarter(dollars)
    if 0 < dollars < 0.10 and abs(dollars - fare) > 0.0005:   # (what riders accept, between two cents)
        return f"{dollars * 100:.1f}¢"
    if abs(fare - round(fare)) < 1e-9:
        return f"${fmt_money(int(fare))}"
    return f"${fare:,.2f}"


def get_timeline_fare_target(
    year: int,
    *,
    start_year: int = DEFAULT_START_YEAR,
    end_year: int = DEFAULT_END_YEAR,
) -> int:
    """Nominal fare for a calendar year: low at game start, rising toward the timeline cap."""
    _, max_fare = get_nominal_fare_cap(year, start_year=start_year, end_year=end_year)
    return round_fare_to_quarter(max_fare)

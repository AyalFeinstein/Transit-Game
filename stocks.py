"""Share prices of transit companies.

A company's share price is what it is worth per share, moved by the economy:

    price = max(0, cash - debt + fleet value + earnings value) / STOCK_SHARES_OUTSTANDING
            x economy index

* Earnings value: the year's net (after loan payments) x STOCK_EARNINGS_MULTIPLE when it
  makes money, x STOCK_LOSS_MULTIPLE when it loses money (losses weigh on the price).
* Fleet value: what its vehicles cost new (base price, inflated) x STOCK_FLEET_VALUE_SHARE.
* Economy index (1.0 = normal): the long-run market cycle (game_presets.ECONOMY_HISTORY,
  booms above 1, panics and depressions below), how fast the map's population grew last year,
  and a little market noise fixed by the game seed.

Each company's price is recorded at every year end (record_year_end); the Finance tab draws
the last years of that history plus today's estimate (current_price).
"""
import math
import random

from game_presets import (
    ECONOMY_HISTORY, ECONOMY_NOISE, ECONOMY_POPULATION_GROWTH_WEIGHT, STOCK_EARNINGS_MULTIPLE,
    STOCK_FLEET_VALUE_SHARE, STOCK_LOSS_MULTIPLE, STOCK_MIN_PRICE, STOCK_SHARES_OUTSTANDING,
)


def _history(holder, key: str) -> dict:
    data = holder.__dict__.get(key)
    if data is None:
        data = holder.__dict__[key] = {}
    return data


def stock_history(player) -> dict:
    """{year: share price at that year's end} for ``player``."""
    return _history(player, 'stock_history')


def _map_population(ops) -> int:
    try:
        return int(sum((ops.game.get_map().population or {}).values()))
    except Exception:
        return 0


def _market_cycle(year: int) -> float:
    """The long-run market level for ``year`` (1.0 between listed booms and busts)."""
    return float(ECONOMY_HISTORY.get(int(year), 1.0))


def _market_noise(ops, year: int) -> float:
    seed = int(getattr(ops.game, '_ai_rng_seed', 0) or 0)
    rng = random.Random((seed * 1_000_003 + int(year) * 7919) & 0xFFFFFFFF)
    return math.exp(rng.gauss(0.0, ECONOMY_NOISE))


def _population_growth(ops, year: int) -> float:
    """The map's population growth into ``year``. Population only changes at year end, so while
    a year is under way (or before any year is recorded) the last known growth (else the usual
    2%) stands in."""
    econ = _history(ops.game, 'economy_history')
    previous = econ.get(int(year) - 1)
    if not previous or not previous.get('population'):
        return 0.02
    population = _map_population(ops)
    if population == previous['population']:
        return float(previous.get('growth', 0.02))
    return population / previous['population'] - 1.0


def economy_index(ops, year: int) -> float:
    """How well the economy is doing in ``year`` (1.0 = normal)."""
    year = int(year)
    econ = _history(ops.game, 'economy_history')
    if year in econ:
        return econ[year]['index']
    growth = _population_growth(ops, year)
    # Population growth above the usual ~2% a year lifts the economy; shrinking hurts it.
    growth_factor = 1.0 + ECONOMY_POPULATION_GROWTH_WEIGHT * (growth - 0.02)
    index = _market_cycle(year) * max(0.5, min(1.5, growth_factor)) * _market_noise(ops, year)
    return max(0.2, min(2.0, index))


def _fleet_value(ops, player, year: int) -> float:
    from inflation_utils import get_inflation_factor
    vehicles = []
    for ts in getattr(player, 'trainsets', None) or []:
        vehicles.append(getattr(ts, 'locomotive', None))
        vehicles.extend(getattr(ts, 'cars', None) or [])
    for attr in ('locomotives', 'railcars', 'buses', 'ferries'):
        vehicles.extend(getattr(player, attr, None) or [])
    base = sum(float(getattr(v, 'base_price', 0) or 0) for v in vehicles if v is not None)
    try:
        inflation = get_inflation_factor(
            year, start_year=ops.get_timeline_start_year(), end_year=ops.get_timeline_end_year())
    except Exception:
        inflation = 1.0
    return base * inflation * STOCK_FLEET_VALUE_SHARE


def share_price(ops, player, year: int, yearly_net: float) -> float:
    """Price of one share of ``player`` given its yearly net (after loan payments)."""
    if ops.is_player_eliminated(player):
        return STOCK_MIN_PRICE
    import loans
    cash = float(ops.get_player_money(player))
    debt = float(loans.total_debt(player)) if hasattr(loans, 'total_debt') else float(
        sum(l['balance'] for l in loans.loans_of(player)))
    net = float(yearly_net or 0)
    earnings = net * (STOCK_EARNINGS_MULTIPLE if net >= 0 else STOCK_LOSS_MULTIPLE)
    value = max(0.0, cash - debt + _fleet_value(ops, player, year) + earnings)
    return max(STOCK_MIN_PRICE, round(value / STOCK_SHARES_OUTSTANDING * economy_index(ops, year), 2))


def _yearly_net(ops, player, year: int) -> float:
    try:
        summary = ops.get_player_financial_summary(player, year) or {}
    except Exception:
        summary = {}
    payments = sum(int(l['payment']) for l in ops.get_player_loans(player))
    return float(summary.get('net', 0) or 0) - payments


def current_price(ops, player) -> float:
    """Today's estimated share price (this year's expected net)."""
    year = ops.get_year()
    return share_price(ops, player, year, _yearly_net(ops, player, year))


def record_year_end(ops, finished_year: int, nets: dict) -> None:
    """Fix the economy index for ``finished_year`` and record every company's share price.

    ``nets``: {player: settled yearly net after loan payments}.
    """
    year = int(finished_year)
    econ = _history(ops.game, 'economy_history')
    index = economy_index(ops, year)
    econ[year] = {'index': index, 'population': _map_population(ops),
                  'growth': _population_growth(ops, year)}
    for player, net in nets.items():
        stock_history(player)[year] = share_price(ops, player, year, net)
        value_history(player)[year] = company_value(ops, player, year)


def recent_prices(ops, player, years: int = 10) -> list:
    """[(year, price, economy index)] for the last ``years`` recorded year ends, then today's
    estimate (marked by year = current year)."""
    hist = stock_history(player)
    econ = _history(ops.game, 'economy_history')
    now = ops.get_year()
    past = sorted(y for y in hist if y < now)[-(years - 1):] if years > 1 else []
    points = [(y, hist[y], econ.get(y, {}).get('index', 1.0)) for y in past]
    points.append((now, current_price(ops, player), economy_index(ops, now)))
    return points


# --- CPI / inflation monitor (Finance tab) ---------------------------------------------------

def value_history(player) -> dict:
    """{year: company value at that year's end} for ``player``."""
    return _history(player, 'value_history')


def company_value(ops, player, year: int) -> float:
    """What a company is worth in that year's dollars: cash - debt + its vehicles."""
    if ops.is_player_eliminated(player):
        return 0.0
    import loans
    cash = float(ops.get_player_money(player))
    debt = float(sum(l['balance'] for l in loans.loans_of(player)))
    return cash - debt + _fleet_value(ops, player, year)


def cpi(ops, year: int) -> float:
    """Consumer price index: 100 in the timeline's first year, rising with the game's inflation."""
    from inflation_utils import get_inflation_factor
    try:
        start, end = ops.get_timeline_start_year(), ops.get_timeline_end_year()
    except Exception:
        start, end = 1830, 2050
    return 100.0 * get_inflation_factor(int(year), start_year=start, end_year=end)


def inflation_monitor(ops, player, years: int = 10) -> list:
    """[(year, CPI, company value)] for the last ``years`` recorded year ends, then today
    (year = current year). Years recorded before company values were kept use the share
    price history (value per share, without the economy's swing)."""
    values = value_history(player)
    prices = stock_history(player)
    econ = _history(ops.game, 'economy_history')
    now = ops.get_year()
    past = sorted(y for y in set(values) | set(prices) if y < now)[-(years - 1):] if years > 1 else []
    points = []
    for y in past:
        if y in values:
            value = values[y]
        else:
            index = econ.get(y, {}).get('index', 1.0) or 1.0
            value = prices[y] * STOCK_SHARES_OUTSTANDING / index
        points.append((y, cpi(ops, y), float(value)))
    points.append((now, cpi(ops, now), company_value(ops, player, now)))
    return points


def against_inflation(points) -> dict:
    """How the company did against prices over ``points`` (from inflation_monitor): the CPI's
    and the company value's change from the first year with a positive value, and the real
    change (value growth after inflation). None values when there is no positive start."""
    base = next((p for p in points if p[2] > 0), None)
    if base is None or not points:
        return {'base_year': None, 'cpi_change': None, 'value_change': None, 'real_change': None}
    last = points[-1]
    cpi_ratio = last[1] / base[1] if base[1] > 0 else 1.0
    value_ratio = last[2] / base[2]
    return {
        'base_year': base[0],
        'cpi_change': cpi_ratio - 1.0,
        'value_change': value_ratio - 1.0,
        'real_change': value_ratio / cpi_ratio - 1.0,
    }

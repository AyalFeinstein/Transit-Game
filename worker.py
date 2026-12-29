"""Worker system for the game"""
from typing import Dict

from game_presets import RECURRING_COST_LEVEL

class WorkerType:
    """Represents a type of worker"""
    def __init__(self, name: str, base_salary: float, description: str = ""):
        self.name = name
        self.base_salary = base_salary
        self.description = description
        self.salary_multiplier = 1.0  # (pay is set per company on its WorkerRental; this stays 1)

    def set_salary_multiplier(self, multiplier: float):
        """Set the salary multiplier (e.g., 1.0 = base, 1.5 = 50% increase)"""
        self.salary_multiplier = clamp_salary_multiplier(multiplier)

    def get_salary_multiplier(self) -> float:
        """Get the current salary multiplier"""
        return self.salary_multiplier

    def __setstate__(self, state):
        # Saved games keep their own copy of each worker type; take the current base salary.
        self.__dict__.update(state)
        current = BASE_SALARIES.get(self.__dict__.get('name'))
        if current is not None:
            self.base_salary = current

    def get_yearly_cost(self, current_year: int = 1830, multiplier: float = None) -> int:
        """Yearly pay of one worker: base salary times calendar inflation (1x-10x, as marketplace
        prices) times the pay multiplier (this type's own unless ``multiplier`` is given)."""
        from inflation_utils import get_inflation_factor
        inflation_factor = get_inflation_factor(current_year, max_factor=10.0)
        mult = self.salary_multiplier if multiplier is None else multiplier
        return int(self.base_salary * inflation_factor * mult)


SALARY_MULTIPLIER_MIN = 0.5
SALARY_MULTIPLIER_MAX = 20.0   # (5x until 28 December 2026)


def pay_below_demand(pay: float, demand: float) -> bool:
    """True when ``pay`` is less than the least the workers accept, compared as shown (to two
    decimals, e.g. 1.10x): pay of 1.1x meets a demand shown as 1.10x."""
    return round(float(pay), 2) < round(float(demand or 0), 2)


def clamp_salary_multiplier(multiplier: float) -> float:
    return max(SALARY_MULTIPLIER_MIN, min(SALARY_MULTIPLIER_MAX, float(multiplier)))


# Base yearly salary per worker type (1830 money, before inflation and the salary multiplier).
# Tripled from 281.25 / 281.25 / 70.3125 / 562.5, raised 20% twice, cut to 3/4, then halved three times.
# Engineers were then halved again, and then all were halved (so small companies can survive).
# (Raised by half on 4 December 2026, construction workers back to their old pay; then all cut 15%
# on 6 December 2026, then raised 20% and halved: pay now starts low and rises with inflation and
# with the worker protection laws, which raise the least pay workers accept; see game_presets.
# Cut 10% on 7 December 2026; raised 30% with the other recurring costs on 18 December 2026.)
BASE_SALARIES = {
    "Engineer": RECURRING_COST_LEVEL * 691.98046875 * 0.85 * 1.2 * 0.5 * 0.9 * 1.3 * 1.2 * 1.5 * 0.6 * 0.9,   # (x1.2, then x1.5, with the recurring costs on 20 December 2026; cut 40% on 24 December 2026, and 10% on 28 December 2026)
    "Construction Worker": RECURRING_COST_LEVEL * 922.640625 * 0.85 * 1.2 * 0.5 * 0.9 * 1.3 * 1.2 * 1.5 * 0.6 * 0.9,   # (x1.2, then x1.5, with the recurring costs on 20 December 2026; cut 40% on 24 December 2026, and 10% on 28 December 2026)
    "Maintenance Worker": RECURRING_COST_LEVEL * 345.990234375 * 0.85 * 1.2 * 0.5 * 0.9 * 1.3 * 1.2 * 1.5 * 0.6 * 0.9,   # (x1.2, then x1.5, with the recurring costs on 20 December 2026; cut 40% on 24 December 2026, and 10% on 28 December 2026)
    "Lawyer": RECURRING_COST_LEVEL * 2767.921875 * 0.85 * 1.2 * 0.5 * 0.9 * 1.3 * 1.2 * 1.5 * 0.6 * 0.9,   # (x1.2, then x1.5, with the recurring costs on 20 December 2026; cut 40% on 24 December 2026, and 10% on 28 December 2026)
}

ENGINEER = WorkerType("Engineer", base_salary=BASE_SALARIES["Engineer"], description="Required to operate trainsets")
CONSTRUCTION_WORKER = WorkerType("Construction Worker", base_salary=BASE_SALARIES["Construction Worker"], description="Required to build lines (stations need none)")
MAINTENANCE_WORKER = WorkerType("Maintenance Worker", base_salary=BASE_SALARIES["Maintenance Worker"], description="Improves quality of lines and stations")
LAWYER = WorkerType("Lawyer", base_salary=BASE_SALARIES["Lawyer"], description="Helps win lawsuits")

class WorkerRental:
    """A company's rental of workers of one type. The company sets their pay (salary_multiplier);
    demanded_multiplier is the least pay they accept: 1x, raised by worker protection laws
    (kept in step with the company's floor by Game.sync_worker_demands)."""
    def __init__(self, worker_type: WorkerType, quantity: int, current_year: int,
                 salary_multiplier: float = 1.0, demanded_multiplier: float = 1.0):
        self.worker_type = worker_type
        self.quantity = quantity
        self.rental_year = current_year
        self.strike_turns_remaining = 0  # Number of turns workers are on strike
        self.salary_multiplier = clamp_salary_multiplier(salary_multiplier)
        self.demanded_multiplier = float(demanded_multiplier)

    def __setstate__(self, state):
        self.__dict__.update(state)
        if 'salary_multiplier' not in state:   # games saved when pay was shared by every company
            wt = state.get('worker_type')
            self.salary_multiplier = float(getattr(wt, 'salary_multiplier', 1.0) or 1.0)

    def get_salary_multiplier(self) -> float:
        return float(getattr(self, 'salary_multiplier', 1.0))

    def set_salary_multiplier(self, multiplier: float, current_year: int = None) -> bool:
        """Set the pay. Paid enough, any warning is withdrawn; cut below the least the workers
        accept (with ``current_year``), they warn at once: a strike can then start no sooner
        than the next year end (advance_turn). Returns True when this gave a new warning."""
        self.salary_multiplier = clamp_salary_multiplier(multiplier)
        if not self.is_underpaid():
            self.strike_warned_year = None   # paid enough: the warning is withdrawn
            return False
        if current_year is not None and self.strike_turns_remaining <= 0 \
                and getattr(self, 'strike_warned_year', None) is None:
            self.strike_warned_year = int(current_year)
            return True
        return False

    def get_yearly_cost(self, current_year: int) -> int:
        """Get the yearly cost for this rental"""
        return self.worker_type.get_yearly_cost(current_year, self.get_salary_multiplier()) * self.quantity

    def is_on_strike(self) -> bool:
        """Check if workers are currently on strike"""
        return self.strike_turns_remaining > 0

    def is_underpaid(self) -> bool:
        """Paid less than the least the workers accept."""
        return pay_below_demand(self.get_salary_multiplier(), self.demanded_multiplier)

    def advance_turn(self, current_year: int):
        """Year end (``current_year`` is the year starting): count down a strike, or start one
        when the workers are still underpaid and were warned in the turn before the one ending
        (a warning always comes first, with a year to respond). A warning given in the turn
        now ending, at a pay cut or at its year end, cannot start a strike until the next."""
        import random
        if self.strike_turns_remaining > 0:
            self.strike_turns_remaining -= 1
            return
        warned_year = getattr(self, 'strike_warned_year', None)
        if not self.is_underpaid():
            self.strike_warned_year = None  # paid enough: the threat is withdrawn
        elif warned_year is not None and warned_year < current_year - 1:
            # The year end that gave the warning reports the old year and advances workers
            # with the new one, so the warning must be at least one full year old.
            self.strike_turns_remaining = random.randint(1, 5)
            self.strike_warned_year = None

    def will_strike_next_turn(self, current_year: int) -> bool:
        """At the end of ``current_year``: underpaid and not already striking, so they strike at a
        later year end unless paid more. Not those warned in an earlier turn: their strike starts at this
        very year end (advance_turn), too late for another warning."""
        warned_year = getattr(self, 'strike_warned_year', None)
        return (self.strike_turns_remaining <= 0 and self.is_underpaid()
                and (warned_year is None or warned_year >= current_year))

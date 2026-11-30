"""Worker system for the game"""
from typing import Dict

class WorkerType:
    """Represents a type of worker"""
    def __init__(self, name: str, base_salary: float, description: str = ""):
        self.name = name
        self.base_salary = base_salary
        self.description = description
        self.salary_multiplier = 1.0  # Player-controlled multiplier for salary
    
    def set_salary_multiplier(self, multiplier: float):
        """Set the salary multiplier (e.g., 1.0 = base, 1.5 = 50% increase)"""
        self.salary_multiplier = max(0.5, min(5.0, multiplier))  # Limit between 0.5x and 5.0x
    
    def get_salary_multiplier(self) -> float:
        """Get the current salary multiplier"""
        return self.salary_multiplier
    
    def __setstate__(self, state):
        # Saved games keep their own copy of each worker type; take the current base salary.
        self.__dict__.update(state)
        current = BASE_SALARIES.get(self.__dict__.get('name'))
        if current is not None:
            self.base_salary = current

    def get_yearly_cost(self, current_year: int = 1830) -> int:
        """Calculate yearly cost with inflation and salary multiplier (same 1×–10× calendar curve as marketplace)."""
        from inflation_utils import get_inflation_factor
        inflation_factor = get_inflation_factor(current_year, max_factor=10.0)
        return int(self.base_salary * inflation_factor * self.salary_multiplier)

# Base yearly salary per worker type (1830 money, before inflation and the salary multiplier).
# Tripled from 281.25 / 281.25 / 70.3125 / 562.5, raised 20% twice, cut to 3/4, then halved three times.
BASE_SALARIES = {
    "Engineer": 1845.28125,
    "Construction Worker": 1845.28125,
    "Maintenance Worker": 461.3203125,
    "Lawyer": 3690.5625,
}

ENGINEER = WorkerType("Engineer", base_salary=BASE_SALARIES["Engineer"], description="Required to operate trainsets")
CONSTRUCTION_WORKER = WorkerType("Construction Worker", base_salary=BASE_SALARIES["Construction Worker"], description="Required to build lines (stations need none)")
MAINTENANCE_WORKER = WorkerType("Maintenance Worker", base_salary=BASE_SALARIES["Maintenance Worker"], description="Improves quality of lines and stations")
LAWYER = WorkerType("Lawyer", base_salary=BASE_SALARIES["Lawyer"], description="Helps win lawsuits")

class WorkerRental:
    """Represents a player's rental of workers"""
    def __init__(self, worker_type: WorkerType, quantity: int, current_year: int):
        self.worker_type = worker_type
        self.quantity = quantity
        self.rental_year = current_year
        self.strike_turns_remaining = 0  # Number of turns workers are on strike
        # Initialize demand based on current year
        import random
        base_demand = 1.0 + (current_year - 1830) * (5.0 - 1.0) / (2050 - 1830)
        base_demand = max(1.0, min(5.0, base_demand))
        variance = base_demand * 0.1
        self.demanded_multiplier = random.uniform(base_demand - variance, base_demand + variance)
        self.demanded_multiplier = max(1.0, min(5.0, self.demanded_multiplier))
    
    def get_yearly_cost(self, current_year: int) -> int:
        """Get the yearly cost for this rental"""
        return self.worker_type.get_yearly_cost(current_year) * self.quantity
    
    def is_on_strike(self) -> bool:
        """Check if workers are currently on strike"""
        return self.strike_turns_remaining > 0
    
    def advance_turn(self, current_year: int):
        """Advance one turn - update strike status and check for new demands"""
        import random
        
        # Reduce strike turns
        if self.strike_turns_remaining > 0:
            self.strike_turns_remaining -= 1
            # Don't update demands during strikes - keep them frozen
            return
        
        # Workers gradually demand more money, ending at 5x by 2050
        # Linear progression from 1.0x in 1830 to 5.0x in 2050
        # Base demand increases linearly with time
        base_demand = 1.0 + (current_year - 1830) * (5.0 - 1.0) / (2050 - 1830)
        base_demand = max(1.0, min(5.0, base_demand))  # Clamp to 1.0-5.0
        
        # Add some random variance (±10%)
        variance = base_demand * 0.1
        self.demanded_multiplier = random.uniform(base_demand - variance, base_demand + variance)
        self.demanded_multiplier = max(1.0, min(5.0, self.demanded_multiplier))  # Clamp to 1.0-5.0
        
        # Check if current salary triggers a strike
        # Strikes only happen if workers are being underpaid by at least 0.5x
        # (i.e., current salary must be at least 0.5x below demand)
        current_multiplier = self.worker_type.get_salary_multiplier()
        
        # Calculate how much underpaid workers are
        underpayment = self.demanded_multiplier - current_multiplier
        
        # Strike happens only if underpaid by at least 0.5x, and only after the player was
        # warned at an earlier year end (a warning always comes first, with a year to respond).
        warned_year = getattr(self, 'strike_warned_year', None)
        if underpayment < 0.5:
            self.strike_warned_year = None  # paid enough: the threat is withdrawn
        elif (self.strike_turns_remaining == 0 and warned_year is not None
              and warned_year < current_year - 1):
            # The year end that gave the warning reports the old year and advances workers
            # with the new one, so the warning must be at least one full year old.
            # Workers go on strike!
            self.strike_turns_remaining = random.randint(1, 5)
            self.strike_warned_year = None
    
    def will_strike_next_turn(self, current_year: int) -> bool:
        """Check if workers will go on strike next turn (before advancing)"""
        # If already on strike, they won't start a new strike next turn (they're already striking)
        if self.strike_turns_remaining > 0:
            return False
        
        current_multiplier = self.worker_type.get_salary_multiplier()
        
        # Check if current salary would trigger a strike with current demand
        current_underpayment = self.demanded_multiplier - current_multiplier
        
        # If already underpaid by 0.5x or more, they will strike next turn
        if current_underpayment >= 0.5:
            return True
        
        # Also check what demand will be next year (simulating advance_turn logic)
        next_year = current_year + 1
        base_demand = 1.0 + (next_year - 1830) * (5.0 - 1.0) / (2050 - 1830)
        base_demand = max(1.0, min(5.0, base_demand))
        
        # The actual demand next year will be base_demand ± 10%, so check worst case
        # (highest possible demand = base_demand + 10%)
        variance = base_demand * 0.1
        max_possible_demand = base_demand + variance
        max_possible_demand = max(1.0, min(5.0, max_possible_demand))
        
        # Check if current salary would trigger a strike with next year's max possible demand
        future_underpayment = max_possible_demand - current_multiplier
        
        # Will strike if underpaid by at least 0.5x next turn
        return future_underpayment >= 0.5


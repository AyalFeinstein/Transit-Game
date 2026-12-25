"""Event system for timeline-based game events"""

class GameEvent:
    """Represents a game event that occurs at a specific year"""
    def __init__(self, name: str, year: int, description: str):
        self.name = name
        self.year = year
        self.description = description
    
    def is_active(self, current_year: int) -> bool:
        """Check if this event is active at the given year"""
        return current_year >= self.year
    
    def get_effect(self, current_year: int) -> dict:
        """Get the effect of this event at the given year. Returns a dict of effect modifiers."""
        if not self.is_active(current_year):
            return {}
        return {}


class AreaGrowthBonusEvent(GameEvent):
    """Extra yearly population growth inside some areas between two years (inclusive).

    ``areas`` is a sequence of lat/lon boxes (dicts with min_lat, max_lat, min_lon, max_lon);
    a place inside any of them grows ``bonus`` faster each year (0.01 = 1% more). Maps list
    these in their own files (see a preset's ``get_events``).
    """
    def __init__(self, name: str, start_year: int, end_year: int, areas, bonus: float, description: str = ""):
        super().__init__(name=name, year=int(start_year), description=description or name)
        self.end_year = int(end_year)
        self.areas = tuple(dict(a) for a in areas)
        self.bonus = float(bonus)

    def get_effect(self, current_year: int) -> dict:
        if not (self.year <= current_year <= self.end_year):
            return {}
        return {
            'area_population_change': {'bounds_list': self.areas, 'change_percent': self.bonus},
            'description': f"{self.name}: {self.bonus * 100:.1f}% extra yearly growth",
        }


class AutomobileInventionEvent(GameEvent):
    """The automobile becomes widely available. It no longer cuts the population: cars are an
    option every trip can take instead (ridership_matrix, game_presets.CAR_*), cheaper every
    decade and slower where many people drive."""
    def __init__(self):
        super().__init__(
            name="Invention of the Automobile",
            year=1910,  # Mass production era begins
            description="The automobile becomes widely available, providing competition to rail transport"
        )

    def get_effect(self, current_year: int) -> dict:
        if not self.is_active(current_year):
            return {}
        return {'description': "Cars compete with transit: cheaper every decade, slower where many drive"}


class Covid19Event(GameEvent):
    """COVID-19 pandemic, which dramatically reduces profits temporarily. No longer part of the
    timeline (RareDisasterEvent's Global Pandemic replaces it); kept so older saves and rulesets
    that list it still load."""
    def __init__(self):
        super().__init__(
            name="COVID-19 Pandemic",
            year=2020,
            description="The COVID-19 pandemic causes massive disruption to public transit"
        )
    
    def get_effect(self, current_year: int) -> dict:
        """Suppress transit line profits (ridership demand) without applying a city-wide population cut."""
        if not self.is_active(current_year):
            return {}
        years_since_start = current_year - self.year
        if years_since_start < 0:
            return {}
        recovery_period = 4
        if years_since_start > recovery_period:
            return {}
        recovery_progress = years_since_start / recovery_period
        # Year 2020: strong ridership hit; linear recovery to normal by start of year after the 4th recovery year
        profit_multiplier = 0.35 + 0.65 * recovery_progress
        pct = int(round(profit_multiplier * 100))
        return {
            'profit_multiplier': profit_multiplier,
            'description': f"COVID-19 pandemic: transit demand at ~{pct}% of normal, recovering over {recovery_period} years",
        }


class WorkerProtectionActEvent(GameEvent):
    """1925 Worker Protection Act - prevents firing workers on strike"""
    def __init__(self):
        super().__init__(
            name="Worker Protection Act",
            year=__import__('game_presets').WORKER_PROTECTION_ACT_YEAR,
            description="New labor laws protect workers on strike from being fired and give workers weekends"
        )
    
    def get_effect(self, current_year: int) -> dict:
        """This event doesn't affect profits, but prevents firing workers on strike"""
        if not self.is_active(current_year):
            return {}
        return {
            'prevents_firing_striking_workers': True,
            'description': "Worker Protection Act: Cannot fire workers who are on strike"
        }


class TrustBustingEvent(GameEvent):
    """1904 Trust Busting - allows monopolizing lawsuits"""
    def __init__(self):
        super().__init__(
            name="Trust Busting",
            year=1904,
            description="Antitrust laws allow lawsuits against monopolistic practices"
        )
    
    def get_effect(self, current_year: int) -> dict:
        """This event enables monopolizing lawsuits"""
        if not self.is_active(current_year):
            return {}
        return {
            'allows_monopolizing_lawsuits': True,
            'description': "Trust Busting: You can now sue for monopolizing practices"
        }


class EnvironmentalProtectionActEvent(GameEvent):
    """1970 Environmental Protection Act - enables EPA"""
    def __init__(self):
        super().__init__(
            name="Environmental Protection Act",
            year=1970,
            description="Environmental Protection Agency is established and can sue for environmental damage"
        )
    
    def get_effect(self, current_year: int) -> dict:
        """This event enables EPA lawsuits"""
        if not self.is_active(current_year):
            return {}
        return {
            'enables_epa_lawsuits': True,
            'description': "Environmental Protection Act: EPA can now sue for environmental damage"
        }


class GovernmentAutomobilePreferenceEvent(GameEvent):
    """Mid-1940s to 1970s: Government policies favor automobiles over public transportation"""
    def __init__(self):
        super().__init__(
            name="Government Automobile Preference",
            year=1945,
            description="Post-WWII government policies heavily favor automobile infrastructure over public transportation, leading to highway construction, suburbanization, and reduced transit funding"
        )
        self.end_year = 1975  # Event ends in mid-1970s when environmental concerns rise
    
    def get_effect(self, current_year: int) -> dict:
        """Higher construction costs for public transit, peaking in 1960 and gone by 1975."""
        if not self.is_active(current_year) or current_year > self.end_year:
            return {}
        
        years_since_start = current_year - self.year
        total_period = self.end_year - self.year  # 30 years (1945-1975)
        
        if total_period == 0:
            return {}
        
        # Effect peaks around 1960 (midpoint) and gradually decreases by 1975
        # Peak effect: 30% construction cost increase (cars themselves compete as a way to travel:
        # see ridership_matrix; this event no longer cuts the population)
        peak_year = 1960
        if current_year <= peak_year:
            progress = min(1.0, years_since_start / max(1, peak_year - self.year))
            construction_cost_multiplier = 1.0 + progress * 0.30
        else:
            progress = min(1.0, (current_year - peak_year) / max(1, self.end_year - peak_year))
            construction_cost_multiplier = 1.30 - 0.30 * progress
        return {
            'construction_cost_multiplier': construction_cost_multiplier,
            'description': f"Government automobile preference increases construction costs by {(construction_cost_multiplier-1.0)*100:.1f}%"
        }


class PopulationEvent(GameEvent):
    """Random population change event (2-8% increase or decrease)"""
    def __init__(self, year: int, change_percent: float, description: str = ""):
        super().__init__(
            name="Population Change",
            year=year,
            description=description
        )
        self.change_percent = change_percent  # Positive for increase, negative for decrease
    
    def get_effect(self, current_year: int) -> dict:
        """Get the population change effect"""
        if not self.is_active(current_year) or current_year != self.year:
            return {}
        return {
            'population_change_percent': self.change_percent,
            'description': self.description
        }


class EconomicEvent(GameEvent):
    """A boom, bust, recession or depression (game_presets.ECONOMIC_EVENT_TYPES) of severity 1-5,
    lasting several years. It changes how many trips people make: riders on every line fall (or
    rise, in a boom) by up to its severity's share (ECONOMIC_DOWNTURN_TRIP_LOSS or
    ECONOMIC_BOOM_TRIP_GAIN), building up to its worst year and wearing off after it."""
    def __init__(self, year: int, kind: str, severity: int):
        from game_presets import (
            ECONOMIC_BOOM_TRIP_GAIN, ECONOMIC_DOWNTURN_TRIP_LOSS, ECONOMIC_EVENT_TYPES,
        )
        spec = ECONOMIC_EVENT_TYPES.get(kind) or {}
        severity = max(1, min(5, int(severity)))
        self.kind = kind
        self.severity = severity
        self.boom = bool(spec.get('boom', False))
        years = spec.get('years') or {}
        self.duration = max(2, int(years.get(severity, 2) or 2))
        self.peak_index = int(round(float(spec.get('peak_at', 0.0) or 0.0) * (self.duration - 1)))
        table = ECONOMIC_BOOM_TRIP_GAIN if self.boom else ECONOMIC_DOWNTURN_TRIP_LOSS
        self.peak_change = float(table.get(severity, 0.0)) * (1.0 if self.boom else -1.0)
        self.end_year = int(year) + self.duration - 1
        change = f"{'up' if self.boom else 'down'} as much as {abs(self.peak_change) * 100:.0f}%"
        description = (f"{spec.get('description') or kind}. Ridership on every line is {change} "
                       f"over the next {self.duration} years ({int(year)}-{self.end_year}).")
        super().__init__(name=f"{kind} (Severity {severity})", year=int(year), description=description)

    def ridership_change(self, current_year: int) -> float:
        """Share of trips gained (positive) or lost (negative) in ``current_year``."""
        k = int(current_year) - int(self.year)
        if k < 0 or k >= self.duration:
            return 0.0
        p = self.peak_index
        strength = (k + 1) / (p + 1) if k <= p else (self.duration - k) / (self.duration - p)
        return self.peak_change * strength

    def get_effect(self, current_year: int) -> dict:
        change = self.ridership_change(current_year)
        if change == 0.0:
            return {}
        return {
            'economic_event': True,
            'ridership_multiplier': 1.0 + change,
            'description': f"{self.name}: ridership {change * 100:+.0f}% this year",
        }


class EventSystem:
    """Manages game events"""
    def __init__(self, natural_disaster_frequency: float = 1.0):
        self.events = []
        self.last_population_event_year = None
        self.natural_disaster_frequency = natural_disaster_frequency
        self._register_default_events()
    
    def _register_default_events(self):
        """Register default game events"""
        self.events.append(AutomobileInventionEvent())
        # (Epidemics and pandemics are rare disasters at random: check_and_create_rare_disaster.)
        self.events.append(WorkerProtectionActEvent())
        self.events.append(TrustBustingEvent())
        self.events.append(EnvironmentalProtectionActEvent())
        self.events.append(GovernmentAutomobilePreferenceEvent())
    
    def add_event(self, event: GameEvent):
        """Add a custom event"""
        self.events.append(event)
    
    def get_active_events(self, current_year: int) -> list[GameEvent]:
        """Get all events active at the given year"""
        return [event for event in self.events if event.is_active(current_year)]
    
    def get_combined_effects(self, current_year: int) -> dict:
        """Get combined effects of all active events"""
        combined = {
            'profit_multiplier': 1.0,  # Start with no modification
            'descriptions': [],
            'population_change_percent': 0.0,
            'population_reduction': 0.0,  # Cumulative population reduction (0.0 to 1.0)
            'area_population_changes': {},  # Area-specific population changes
            'construction_cost_multiplier': 1.0,  # Construction cost multiplier
            'ridership_multiplier': 1.0,  # Trips people make (economic booms and downturns)
        }
        
        for event in self.get_active_events(current_year):
            effect = event.get_effect(current_year)
            if 'profit_multiplier' in effect:
                # Multiply profit multipliers together
                combined['profit_multiplier'] *= effect['profit_multiplier']
            if 'description' in effect:
                combined['descriptions'].append(effect['description'])
            if 'population_change_percent' in effect:
                # Add population changes (can be positive or negative)
                combined['population_change_percent'] += effect['population_change_percent']
            if 'population_reduction' in effect:
                # Take maximum population reduction (events don't stack, use worst case)
                combined['population_reduction'] = max(combined['population_reduction'], effect['population_reduction'])
            if 'area_population_change' in effect:
                # Store area-specific changes by event name
                combined['area_population_changes'][event.name] = effect['area_population_change']
            if 'construction_cost_multiplier' in effect:
                # Multiply construction cost multipliers together
                combined['construction_cost_multiplier'] *= effect['construction_cost_multiplier']
            if 'ridership_multiplier' in effect:
                combined['ridership_multiplier'] *= effect['ridership_multiplier']
        
        return combined
    
    def check_and_create_population_event(self, current_year: int) -> PopulationEvent:
        """Check if a random population event should occur (every 3-7 years)"""
        import random
        
        # Initialize if first time
        if self.last_population_event_year is None:
            self.last_population_event_year = 1830 - random.randint(3, 7)  # Set to allow first event soon
        
        # Calculate years since last event
        years_since_last = current_year - self.last_population_event_year

        # 3-7 years apart, shorter as random events grow more common
        # (game_presets.random_event_chance_multiplier).
        from game_presets import random_event_chance_multiplier
        m = random_event_chance_multiplier(current_year)
        min_gap = max(1, int(round(3 / m)))
        max_gap = max(min_gap + 1, int(round(7 / m)))
        if years_since_last < min_gap:
            return None

        # Past the longest gap, definitely create event; otherwise, random chance by years passed
        if years_since_last >= max_gap or random.random() < (years_since_last - min_gap + 1) / (max_gap - min_gap + 1):
            # Population changes: 70% chance of increase, 30% chance of decrease
            # Increases: 2-8%, Decreases: 2-6% (smaller decreases)
            if random.random() < 0.7:
                # Increase: 2-8%
                change_percent = random.uniform(0.02, 0.08)
            else:
                # Decrease: 2-6%
                change_percent = random.uniform(-0.06, -0.02)
            
            direction = "increased" if change_percent > 0 else "decreased"
            description = f"Population {direction} by {abs(change_percent)*100:.1f}% due to economic changes."
            
            event = PopulationEvent(current_year, change_percent, description)
            self.events.append(event)
            self.last_population_event_year = current_year
            return event
        
        return None
    
    def check_and_create_natural_disaster(self, current_year: int, at_war: bool = False) -> 'NaturalDisasterEvent':
        """Check if a random natural disaster should occur.
        Frequency is adjusted by natural_disaster_frequency parameter.
        Base frequency: every 40-60 years on average (1.0 frequency).
        Higher frequency (e.g., 2.0) = disasters happen more often (every 20-30 years).
        Lower frequency (e.g., 0.5) = disasters happen less often (every 80-120 years).
        After DISASTER_MORE_LIKELY_AFTER_YEAR the frequency is DISASTER_LATE_FREQUENCY_MULTIPLIER
        times higher."""
        import random
        
        # Adjust base interval by frequency (inverse relationship)
        # frequency 1.0 = 40-60 years (avg one per 50), frequency 2.0 = 20-30 years, frequency 0.5 = 80-120 years
        from game_presets import DISASTER_LATE_FREQUENCY_MULTIPLIER, DISASTER_MORE_LIKELY_AFTER_YEAR
        frequency = float(self.natural_disaster_frequency)
        if int(current_year) > int(DISASTER_MORE_LIKELY_AFTER_YEAR):
            frequency *= float(DISASTER_LATE_FREQUENCY_MULTIPLIER)   # more often after 1840
        from game_presets import random_event_chance_multiplier
        frequency *= random_event_chance_multiplier(current_year)
        base_min_years = max(1, int(40 / frequency))
        base_max_years = max(base_min_years + 1, int(60 / frequency))
        
        # Initialize if first time
        if not hasattr(self, 'last_natural_disaster_year'):
            self.last_natural_disaster_year = None
        
        # Initialize if first time: as if the last disaster struck recently, so none comes in the
        # game's first FIRST_DISASTER_EARLIEST_YEARS (it used to start 40-60 years "overdue", which
        # made a disaster in the very first year likely). The first one comes later, at random.
        if getattr(self, 'first_disaster_check_year', None) is None:
            self.first_disaster_check_year = int(current_year)
        if self.last_natural_disaster_year is None:
            from game_presets import FIRST_DISASTER_EARLIEST_YEARS
            quiet = max(0, base_min_years - int(FIRST_DISASTER_EARLIEST_YEARS))
            self.last_natural_disaster_year = (int(current_year) - 1) - random.randint(0, quiet)
        
        # A rare disaster (epidemic, pandemic, civil disorder) this year takes the year's place;
        # the physical disasters' clock is left as it was. None in the game's first years either.
        from game_presets import FIRST_DISASTER_EARLIEST_YEARS
        if int(current_year) - int(self.first_disaster_check_year) >= int(FIRST_DISASTER_EARLIEST_YEARS):
            rare = self.check_and_create_rare_disaster(current_year, at_war=at_war)
            if rare is not None:
                return rare

        years_since_last = current_year - self.last_natural_disaster_year
        
        if years_since_last < base_min_years:
            return None
        
        max_years = base_max_years
        if years_since_last >= max_years or random.random() < (years_since_last - (base_min_years - 1)) / (max_years - base_min_years + 1):
            # Randomly select one of the four disaster types
            disaster_types = ['Earthquake', 'Fire', 'Tornado', 'Hurricane']
            disaster_type = random.choice(disaster_types)
            
            event = NaturalDisasterEvent(current_year, disaster_type)
            self.events.append(event)
            self.last_natural_disaster_year = current_year
            return event
        
        return None


    def check_and_create_economic_event(self, current_year: int, rng=None) -> 'EconomicEvent':
        """Roll for a boom, bust, recession or depression starting in ``current_year``."""
        return check_and_create_economic_event(self, current_year, rng=rng)

    def ridership_multiplier(self, current_year: int) -> float:
        """How many trips people make in ``current_year`` compared with usual (economic events)."""
        m = 1.0
        for event in active_economic_events(self, current_year):
            m *= 1.0 + event.ridership_change(current_year)
        return max(0.0, m)

    def check_and_create_rare_disaster(self, current_year: int, rng=None, at_war: bool = False) -> 'RareDisasterEvent':
        """Roll the rare disasters (game_presets.RARE_DISASTER_TYPES) for ``current_year``: each
        type whose years include it, and that has not struck within its fewest years between,
        strikes with its chance (times natural_disaster_frequency). At most one a year. ``at_war``:
        types with a ``war_chance`` are rolled first, with that chance."""
        import random
        from game_presets import RARE_DISASTER_TYPES
        rng = rng or random
        year = int(current_year)
        last = getattr(self, 'last_rare_disaster_years', None)
        if last is None:
            last = self.last_rare_disaster_years = {}
        from game_presets import random_event_chance_multiplier
        frequency = max(0.0, float(getattr(self, 'natural_disaster_frequency', 1.0) or 0.0))
        if at_war:
            for name, spec in RARE_DISASTER_TYPES.items():
                if (spec.get('war_chance') and rare_disaster_possible(name, year)
                        and rng.random() < float(spec['war_chance']) * frequency):
                    event = RareDisasterEvent(year, name)
                    self.events.append(event)
                    last[name] = year
                    return event
        frequency *= random_event_chance_multiplier(year)
        for name, spec in RARE_DISASTER_TYPES.items():
            if not rare_disaster_possible(name, year) or (at_war and spec.get('war_chance')):
                continue
            if name in last and year - int(last[name]) < int(spec.get('min_gap', 0) or 0):
                continue
            if rng.random() < float(spec.get('chance', 0) or 0) * frequency:
                event = RareDisasterEvent(year, name)
                self.events.append(event)
                last[name] = year
                return event
        return None


def _weighted_choice(rng, weights: dict):
    total = float(sum(max(0.0, float(w)) for w in weights.values()))
    if total <= 0:
        return next(iter(weights))
    pick = rng.random() * total
    for key, w in weights.items():
        pick -= max(0.0, float(w))
        if pick < 0:
            return key
    return list(weights)[-1]


def active_economic_events(event_system, year: int) -> list:
    """The economic events (EconomicEvent) changing ridership in ``year``."""
    return [e for e in getattr(event_system, 'events', []) or []
            if isinstance(e, EconomicEvent) and e.ridership_change(year) != 0.0]


def check_and_create_economic_event(event_system, current_year: int, rng=None):
    """Roll for a new boom, bust, recession or depression starting in ``current_year`` (None if
    none starts). One runs at a time, with ECONOMIC_EVENT_MIN_GAP_YEARS between them; the chance
    is ECONOMIC_EVENT_CHANCE times game_presets.random_event_chance_multiplier."""
    import random
    from game_presets import (
        ECONOMIC_EVENT_CHANCE, ECONOMIC_EVENT_MIN_GAP_YEARS, ECONOMIC_EVENT_TYPES,
        ECONOMIC_SEVERE_DOWNTURN_MIN_GAP_YEARS, ECONOMIC_SEVERITY_WEIGHTS,
        random_event_chance_multiplier,
    )
    rng = rng or random
    year = int(current_year)
    past = [e for e in getattr(event_system, 'events', []) or [] if isinstance(e, EconomicEvent)]
    if any(e.year <= year <= e.end_year + int(ECONOMIC_EVENT_MIN_GAP_YEARS) for e in past):
        return None
    chance = float(ECONOMIC_EVENT_CHANCE) * random_event_chance_multiplier(year)
    if rng.random() >= chance:
        return None
    kind = _weighted_choice(rng, {k: spec.get('weight', 0) for k, spec in ECONOMIC_EVENT_TYPES.items()})
    weights = dict(ECONOMIC_SEVERITY_WEIGHTS)
    if not ECONOMIC_EVENT_TYPES[kind].get('boom') and any(
            not e.boom and e.severity >= 5 and year - e.year < int(ECONOMIC_SEVERE_DOWNTURN_MIN_GAP_YEARS)
            for e in past):
        weights.pop(5, None)
    severity = _weighted_choice(rng, weights)
    event = EconomicEvent(year, kind, severity)
    event_system.events.append(event)
    return event


def rare_disaster_possible(name: str, year: int) -> bool:
    """Whether the rare disaster ``name`` can strike in ``year`` (its years in
    game_presets.RARE_DISASTER_TYPES)."""
    from game_presets import RARE_DISASTER_TYPES
    spec = RARE_DISASTER_TYPES.get(name)
    if not spec:
        return False
    first, end = spec.get('years', (None, None))
    return (first is None or int(year) >= int(first)) and (end is None or int(year) <= int(end))


def _rare_disaster_series(value, start_year: int) -> tuple:
    """A rare disaster's year-by-year effect: a tuple, or {from year: tuple} (the latest
    from-year at or before the year it struck)."""
    if isinstance(value, dict):
        chosen = ()
        for from_year in sorted(value):
            if int(start_year) >= int(from_year):
                chosen = value[from_year]
        return tuple(chosen or ())
    return tuple(value or ())


class NaturalDisasterEvent(GameEvent):
    """Natural disaster events that cause damage to infrastructure"""
    def __init__(self, year: int, disaster_type: str):
        self.disaster_type = disaster_type
        descriptions = {
            'Earthquake': "A major earthquake has struck, causing significant damage to rail infrastructure",
            'Fire': "A massive fire has spread through the region, damaging stations and rail lines",
            'Tornado': "A powerful tornado has torn through the area, destroying rail infrastructure",
            'Hurricane': "A devastating hurricane has hit the region, flooding and damaging transit systems"
        }
        super().__init__(
            name=f"{disaster_type} Disaster",
            year=year,
            description=descriptions.get(disaster_type, "A natural disaster has occurred")
        )
        self.damage_applied = False  # Track if damage has been applied
    
    def get_effect(self, current_year: int) -> dict:
        """Get the effect of the disaster - only active in the year it occurs and recovery period"""
        if not self.is_active(current_year):
            return {}
        
        # Check if still in recovery period
        years_since = current_year - self.year
        recovery_years = self.get_recovery_years()
        
        if years_since < 0 or years_since >= recovery_years:
            return {}
        
        # Effects vary by disaster type
        effects = {
            'Earthquake': {
                'infrastructure_damage': 0.3,  # 30% of lines/stations damaged
                'profit_reduction': 0.5,  # 50% profit reduction during recovery
                'repair_cost_multiplier': 1.5  # 50% more expensive to repair
            },
            'Fire': {
                'infrastructure_damage': 0.25,  # 25% of lines/stations damaged
                'profit_reduction': 0.4,  # 40% profit reduction during recovery
                'repair_cost_multiplier': 1.2  # 20% more expensive to repair
            },
            'Tornado': {
                'infrastructure_damage': 0.35,  # 35% of lines/stations damaged
                'profit_reduction': 0.45,  # 45% profit reduction during recovery
                'repair_cost_multiplier': 1.3  # 30% more expensive to repair
            },
            'Hurricane': {
                'infrastructure_damage': 0.4,  # 40% of lines/stations damaged
                'profit_reduction': 0.6,  # 60% profit reduction during recovery
                'repair_cost_multiplier': 1.6  # 60% more expensive to repair
            }
        }
        
        disaster_effect = effects.get(self.disaster_type, {
            'infrastructure_damage': 0.3,
            'profit_reduction': 0.5,
            'repair_cost_multiplier': 1.5
        })
        
        return {
            'natural_disaster': True,
            'disaster_type': self.disaster_type,
            'infrastructure_damage': disaster_effect['infrastructure_damage'],
            'profit_reduction': disaster_effect['profit_reduction'],
            'repair_cost_multiplier': disaster_effect['repair_cost_multiplier'],
            'description': self.description
        }
    
    def get_recovery_years(self) -> int:
        """Get number of years the disaster effects last"""
        recovery_years = {
            'Earthquake': 2,
            'Fire': 1,
            'Tornado': 2,
            'Hurricane': 3
        }
        return recovery_years.get(self.disaster_type, 2)



class RareDisasterEvent(NaturalDisasterEvent):
    """A rare disaster (game_presets.RARE_DISASTER_TYPES): an epidemic, a pandemic or civil
    disorder, which strikes at random only in years it could happen. Year by year from the year
    it strikes it can cut the population and line profits; civil disorder also damages lines
    and stations (the year it strikes)."""
    def __init__(self, year: int, disaster_type: str):
        from game_presets import RARE_DISASTER_TYPES
        spec = RARE_DISASTER_TYPES.get(disaster_type, {})
        GameEvent.__init__(self, name=disaster_type, year=int(year),
                           description=spec.get('description') or f"{disaster_type} strikes the region")
        self.disaster_type = disaster_type
        self.damage_applied = False
        self.population_reduction = _rare_disaster_series(spec.get('population_reduction'), year)
        self.profit_reduction = _rare_disaster_series(spec.get('profit_reduction'), year)
        self.infrastructure_damage = float(spec.get('infrastructure_damage', 0) or 0)

    def get_recovery_years(self) -> int:
        return max(1, len(self.population_reduction), len(self.profit_reduction))

    def get_effect(self, current_year: int) -> dict:
        if not self.is_active(current_year):
            return {}
        k = int(current_year) - int(self.year)
        if k < 0 or k >= self.get_recovery_years():
            return {}
        population = self.population_reduction[k] if k < len(self.population_reduction) else 0.0
        profit = self.profit_reduction[k] if k < len(self.profit_reduction) else 0.0
        effect = {
            'natural_disaster': True,
            'rare_disaster': True,
            'disaster_type': self.disaster_type,
            'infrastructure_damage': self.infrastructure_damage if k == 0 else 0.0,
            'profit_reduction': float(profit),
            'repair_cost_multiplier': 1.0,
            'description': self.description,
        }
        if population > 0:
            effect['population_reduction'] = float(population)
        return effect

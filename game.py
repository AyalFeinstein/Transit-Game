from map import Map
from player import Player
from timeline import Timeline
from line import Line
from marketplace import Marketplace
from events import EventSystem
from worker import ENGINEER, CONSTRUCTION_WORKER, MAINTENANCE_WORKER, LAWYER



class Game:
    def __init__(self,
                 players: list[Player],
                 game_map: Map,
                 timeline: Timeline,
                 marketplace: Marketplace,
                 is_playing: bool = False,
                 worker_replenishment_rate: float = 1.0,
                 natural_disaster_frequency: float = 1.0,
                 random_ai_spawn_enabled: bool = True,
                 merge_enabled: bool = True,
                 merge_ai_ai_enabled: bool = True,
                 merge_ai_human_enabled: bool = True,
                 merge_human_human_enabled: bool = True,
                 inflation_rate: float = 1.0,
                 random_ai_spawn_interval_years: int = 30,
                 default_ai_difficulty_for_spawns: str = None,
                 ai_min_population: int = 100,
                 ai_route_candidate_count: int = 8,
                 game_seed: int = None,
                 merge_ai_healthy_profit_threshold_pct: float = 25.0,
                 merge_ai_reject_chance_pct: float = 90.0,
                 merge_ai_min_turns_to_live_for_accept: int = None,
                 merge_ai_min_years_before_consider: int = None,
                 merge_ai_auto_fail_first_n_years: int = None,
                 war_start_chance_per_year: float = None,
                 war_end_chance_per_year: float = None,
                 war_worker_draft_chance_per_year: float = None,
                 war_new_worker_cost_multiplier: float = None,
                 ai_debug_notifications_enabled: bool = True,
                 ):
        self.timeline = timeline
        self.marketplace = marketplace
        self.players = players
        self.map = game_map
        # Set game reference on map so it can access event system
        if hasattr(game_map, '_game'):
            game_map._game = self
        self.is_playing = is_playing
        self.players_by_name = self.calc_players_by_name()
        self.event_system = EventSystem(natural_disaster_frequency)
        
        from map_preset_loader import get_preset_events
        for event in get_preset_events(getattr(game_map, 'map_preset_name', None)):
            self.event_system.add_event(event)
        self.build_queue = []
        self.worker_replenishment_rate = worker_replenishment_rate
        self.random_ai_spawn_enabled = random_ai_spawn_enabled
        self.merge_enabled = merge_enabled
        self.merge_ai_ai_enabled = merge_ai_ai_enabled
        self.merge_ai_human_enabled = merge_ai_human_enabled
        self.merge_human_human_enabled = merge_human_human_enabled
        self.inflation_rate = max(0.1, min(5.0, inflation_rate))
        self.random_ai_spawn_interval_years = max(5, min(200, random_ai_spawn_interval_years))
        from game_presets import AI_DEFAULT_DIFFICULTY, AI_DIFFICULTIES
        self.default_ai_difficulty_for_spawns = default_ai_difficulty_for_spawns if default_ai_difficulty_for_spawns in AI_DIFFICULTIES else AI_DEFAULT_DIFFICULTY
        self.ai_min_population = max(0, ai_min_population)
        self.ai_route_candidate_count = max(2, min(24, int(ai_route_candidate_count)))
        self.ai_debug_notifications_enabled = bool(ai_debug_notifications_enabled)
        self.merge_ai_healthy_profit_threshold_pct = max(0, min(100, merge_ai_healthy_profit_threshold_pct))
        self.merge_ai_reject_chance_pct = max(0, min(100, merge_ai_reject_chance_pct))
        from game_presets import (
            AI_MERGE_MIN_TURNS_TO_LIVE_FOR_ACCEPT,
            AI_MERGE_MIN_YEARS_BEFORE_CONSIDER,
            AI_MERGE_AUTO_FAIL_FIRST_N_YEARS,
        )
        _turns_live_default = AI_MERGE_MIN_TURNS_TO_LIVE_FOR_ACCEPT
        self.merge_ai_min_turns_to_live_for_accept = max(
            0, min(200, int(_turns_live_default if merge_ai_min_turns_to_live_for_accept is None else merge_ai_min_turns_to_live_for_accept))
        )
        self.merge_ai_min_years_before_consider = max(
            0, min(50, int(AI_MERGE_MIN_YEARS_BEFORE_CONSIDER if merge_ai_min_years_before_consider is None else merge_ai_min_years_before_consider))
        )
        self.merge_ai_auto_fail_first_n_years = max(
            0, min(50, int(AI_MERGE_AUTO_FAIL_FIRST_N_YEARS if merge_ai_auto_fail_first_n_years is None else merge_ai_auto_fail_first_n_years))
        )
        from game_presets import (
            WAR_END_CHANCE_PER_YEAR,
            WAR_NEW_WORKER_COST_MULTIPLIER,
            WAR_START_CHANCE_PER_YEAR,
            WAR_WORKER_DRAFT_CHANCE_PER_YEAR,
        )
        self.war_active = False
        self.war_start_chance_per_year = max(0.0, min(1.0, float(
            WAR_START_CHANCE_PER_YEAR if war_start_chance_per_year is None else war_start_chance_per_year)))
        self.war_end_chance_per_year = max(0.0, min(1.0, float(
            WAR_END_CHANCE_PER_YEAR if war_end_chance_per_year is None else war_end_chance_per_year)))
        self.war_worker_draft_chance_per_year = max(0.0, min(1.0, float(
            WAR_WORKER_DRAFT_CHANCE_PER_YEAR if war_worker_draft_chance_per_year is None else war_worker_draft_chance_per_year)))
        self.war_new_worker_cost_multiplier = max(1.0, min(3.0, float(
            WAR_NEW_WORKER_COST_MULTIPLIER if war_new_worker_cost_multiplier is None else war_new_worker_cost_multiplier)))
        # Pacifism law: calendar year through which war *start* chance is reduced (inclusive).
        self._pacifism_until_year = None
        from government import Government
        import random
        import time
        # Use provided seed for reproducibility, else different seed every game
        if game_seed is not None:
            self._ai_rng_seed = int(game_seed) & 0xFFFFFFFF
        else:
            self._ai_rng_seed = (random.getrandbits(32) ^ int(time.time() * 1000)) & 0xFFFFFFFF
        start_year = getattr(timeline, 'initial_year', 1830)
        self.government = Government(start_year, len(players))
        # Next random AI spawn. Only used if random_ai_spawn_enabled.
        spawn_interval = self.random_ai_spawn_interval_years
        half = max(5, spawn_interval // 2)
        self._next_random_ai_spawn_year = start_year + random.randint(spawn_interval - half, spawn_interval + half) if random_ai_spawn_enabled else None
        # Law drafting: lawyers draft laws; occupied lawyers cannot fight lawsuits
        self._law_drafts = []  # list of (player_id, law_type, year_started)
        self._law_drafts_ready = []  # list of (player_id, law_type, target_player_id or None)

    def get_government(self):
        gov = getattr(self, 'government', None)
        if gov is not None:
            # Keep each company's favour bonus (challenge AIs) in step with its difficulty.
            from game_presets import ai_government_favor_multiplier
            gov.set_favor_multipliers({
                p.get_player_id(): ai_government_favor_multiplier(p) for p in (self.players or [])})
        return gov

    def _get_player_available_lawyer_count(self, player) -> int:
        """Lawyers available for lawsuits (total minus those drafting laws); none while they strike."""
        rental = player.get_worker_rental("Lawyer") if hasattr(player, 'get_worker_rental') else None
        if rental is not None and rental.is_on_strike():
            return 0
        total = player.get_lawyer_count()
        drafts = getattr(self, '_law_drafts', [])
        drafting = sum((d[3] if len(d) > 3 else 1) for d in drafts if d[0] == player.get_player_id())
        return max(0, total - drafting)

    def get_players(self):
        return self.players
    
    def get_active_players(self):
        """Return only players who are not eliminated"""
        return [p for p in self.players if not p.is_eliminated]
    
    def release_government_seats(self, player: Player) -> None:
        """A company that goes under loses all its influence in the government: its seats become
        unaffiliated until the next election."""
        government = getattr(self, 'government', None)
        if government is not None:
            government.release_player_seats(player.get_player_id())

    def eliminate_player(self, player: Player):
        """Eliminate a player. Their built lines go straight onto the marketplace (without
        vehicles, which leave with the player); their unfinished construction is dropped."""
        player.eliminate()
        self.release_government_seats(player)
        self.build_queue = [b for b in self.build_queue if b.get('player') is not player]
        year = self.timeline.year
        # A company that goes under in debt (negative money or unpaid loans) has its lines sold
        # off by the bank that lent to it.
        import loans
        in_debt = int(player.get_money()) < 0 or loans.total_debt(player) > 0
        seller = loans.bank_name_for_map(self.map) if in_debt else player.get_name()
        for line_name in list(player.line_names):
            line = self.map.get_lines_by_name().get(line_name)
            if not line:
                continue
            if hasattr(line, 'vehicles'):
                line.vehicles.clear()
            if hasattr(line, 'schedule') and isinstance(line.schedule, dict):
                line.schedule = {k: 0 for k in line.schedule}
            self.map.delete_line(line)
            if len(line.get_route() or []) >= 2:
                self.marketplace.add_line(line, current_year=year, seller=seller)
        player.line_names.clear()
        player.trainsets.clear()

    def add_player(self, player: Player):
        """Add a new player to the game (e.g. from random AI spawn)."""
        self.players.append(player)
        self.players_by_name[player.name] = player
        gov = self.get_government()
        if gov and hasattr(gov, 'add_player'):
            gov.add_player(player.get_player_id())

    def calc_players_by_name(self):
        players_by_name = dict()
        for player in self.players:
            players_by_name[player.name] = player
        return players_by_name

    def get_players_by_name(self):
        return self.players_by_name
    
    def get_marketplace(self):
        return self.marketplace

    def get_map(self):
        return self.map

    def get_timeline(self):
        return self.timeline
    
    def get_event_system(self):
        return self.event_system

    def increase_year(self, event_population_change: float = 0.0, ops=None):
        self.timeline.advance()
        current_year = self.get_year()
        
        # Streets first: people settle along those built this year.
        from street_growth import update_streets
        update_streets(self.map, current_year)

        # Get event effects for population reduction
        event_effects = self.event_system.get_combined_effects(current_year)
        population_reduction = event_effects.get('population_reduction', 0.0)
        
        if hasattr(self.map, 'update_population_over_time'):
            population_change = event_population_change - population_reduction
            self.map.update_population_over_time(
                current_year, population_change,
                area_population_changes=event_effects.get('area_population_changes') or {}, ops=ops,
            )
        
        pass
    
    def calculate_build_time(self, build_type: str, build_data: dict, construction_workers: int) -> int:
        """Calculate build time in turns based on construction workers, elevation, and terrain
        More workers = faster building (minimum 1 turn)
        Underground, elevated, and water construction take longer"""
        if build_type == 'line':
            import math
            points = build_data['points']
            elevation_levels = build_data.get('elevation_levels', None)
            if elevation_levels is None:
                elevation_levels = ['street'] * max(1, len(points) - 1) if points else []
            elif len(elevation_levels) < len(points) - 1:
                elevation_levels = elevation_levels + ['street'] * (len(points) - 1 - len(elevation_levels))
            total_length = 0.0
            total_time_multiplier = 0.0
            segment_count = 0
            if len(points) > 1:
                game_map = self.map
                def is_point_in_water(x, y):
                    if game_map.has_preset_water:
                        from map_preset_loader import preset_is_point_in_water
                        return preset_is_point_in_water(game_map.map_preset_name, x, y, game_map)
                    elif game_map.osm_integration:
                        grid_size = max(game_map.width, game_map.height)
                        center_lat = game_map.map_center_lat or 0.0
                        center_lon = game_map.map_center_lon or 0.0
                        lat, lon = game_map.osm_integration.convert_grid_to_latlon(x, y, center_lat, center_lon, grid_size)
                        return game_map.osm_integration.is_water_at_latlon(lat, lon)
                    return False
                
                for i in range(len(points) - 1):
                    x1, y1 = points[i]
                    x2, y2 = points[i+1]
                    segment_length = math.hypot(x2 - x1, y2 - y1)
                    total_length += segment_length
                    
                    # Time multipliers based on elevation and terrain
                    elevation = elevation_levels[i] if i < len(elevation_levels) else 'street'
                    segment_in_water = is_point_in_water(x1, y1) or is_point_in_water(x2, y2)
                    
                    time_mult = 1.0
                    if elevation == 'above_ground':
                        time_mult = 1.3
                    elif elevation == 'underground':
                        time_mult = 1.5
                    
                    if segment_in_water:
                        time_mult += 0.5 
                    
                    total_time_multiplier += time_mult * segment_length
                    segment_count += 1
            
            if total_length > 0:
                avg_time_multiplier = total_time_multiplier / total_length
            else:
                avg_time_multiplier = 1.0
            
            base_turns = max(1, int(total_length * avg_time_multiplier) + 1)
        elif build_type == 'station':
            num_lines = len(build_data.get('line_names', []))
            base_turns = max(1, num_lines)
        else:
            base_turns = 2
        
        reduction_factor = min(construction_workers * 0.2, 0.8)
        adjusted_turns = max(1, int(base_turns * (1.0 - reduction_factor)))
        
        return adjusted_turns

    def decrease_year(self):
        self.timeline.go_back()

    def reset_year(self):
        self.timeline.reset()

    def get_year(self):
        return self.timeline.get_year()

    def start_game(self):
        self.is_playing = True

    def end_game(self):
        self.is_playing = False

    def create_line(self, name, player, points):
        cy = int(self.get_year())
        tl = self.timeline
        sy = int(getattr(tl, 'initial_year', None) or 1830)
        ey = int(getattr(tl, 'end_year', None) or 2050)
        from inflation_utils import get_timeline_fare_target
        fare = get_timeline_fare_target(cy, start_year=sy, end_year=max(sy + 1, ey))
        the_line = Line(name=name, object_id=None, route=points, owner=player, vehicles=[], fare=fare)
        return the_line

    def __bool__(self):
        return self.is_playing
    
    def line_still_being_built(self, line_name: str) -> bool:
        """True while parts of a new line are still in the build queue: it has not opened yet."""
        for build in (getattr(self, 'build_queue', None) or []):
            if build.get('type') == 'line' and (build.get('data') or {}).get('name') == line_name:
                return True
        return False

    def calc_maitnance_by_player(self, player: Player):
        """Yearly upkeep of the company's lines. A line still being built pays for the segments
        already finished (only those are on the map)."""
        from operations import calc_line_maintenance_with_off_street_surcharge
        total_maitnance = 0
        current_year = self.get_year()
        for line_name in player.line_names:
            line = self.map.get_lines_by_name().get(line_name)
            if line:
                total_maitnance += calc_line_maintenance_with_off_street_surcharge(
                    self.map, line, current_year,
                )
        return total_maitnance
    
    def calc_trainset_maintenance(self, player: Player):
        """Calculate total trainset maintenance costs for a player"""
        total = 0
        current_year = self.get_year()
        for trainset in player.get_trainsets():
            maint_cost = trainset.get_maitnance_costs(current_year)
            if maint_cost is not None:
                total += maint_cost
        return int(total) if total else 0
    
    def resource_prices(self, current_year: int = None) -> dict:
        """Fuel prices per train-hour in ``current_year`` (game_presets.resource_prices_per_train_hour:
        history's changes, RESOURCE_COST_MULTIPLIER and inflation). Electricity is never free."""
        from game_presets import resource_prices_per_train_hour
        if current_year is None:
            current_year = self.get_year()
        return resource_prices_per_train_hour(int(current_year))

    def calc_resource_costs(self, player: Player, current_year: int = None, only_trainset=None,
                            line_parts=None):
        """Train operating cost a year: every vehicle in service pays, for the hours its line's
        timetable runs it (Line.vehicle_hours_each), its fuel's price per train-hour plus the
        flat crew and upkeep rates (game_presets.TRAIN_HOUR_FLAT_RATES). Vehicles waiting in the
        yard, or idle on a line whose schedule does not need them, pay nothing.
        ``only_trainset``: that one vehicle's yearly cost instead (one not in service: what
        running it all year would cost).
        ``line_parts``: line -> the pieces it runs as (Operations.line_service_parts); a line cut
        by damage runs each piece with its own vehicles, each paying its piece's hours."""
        from game_presets import HOURS_PER_YEAR, train_hour_flat_rate
        from line import vehicle_train_hour_price
        if current_year is None:
            current_year = self.get_year()
        prices = self.resource_prices(current_year)
        flat = train_hour_flat_rate(int(current_year))
        map_lines = self.map.get_lines_by_name() if getattr(self, 'map', None) is not None else {}

        def _line_of(vehicle):
            line_name = getattr(vehicle, 'line_assignment', None)
            line = map_lines.get(line_name) if line_name else None
            if line is not None and vehicle in (getattr(line, 'vehicles', None) or []):
                return line
            return next((ln for ln in map_lines.values() if vehicle in (getattr(ln, 'vehicles', None) or [])), None)

        hours_cache = {}

        def _cost(vehicle, line=None, *, idle_runs_all_year=False) -> float:
            try:
                price = vehicle_train_hour_price(vehicle, prices, flat)
            except (AttributeError, TypeError):
                return 0.0
            if price <= 0:
                return 0.0
            if line is None:
                line = _line_of(vehicle)
            if line is None:
                return price * HOURS_PER_YEAR if idle_runs_all_year else 0.0
            key = id(line)
            if key not in hours_cache:
                hours = {}
                try:
                    parts = list(line_parts(line)) if line_parts is not None else [line]
                except Exception:
                    parts = [line]
                for part in parts:
                    try:
                        each = float(part.vehicle_hours_each())
                    except Exception:
                        each = 0.0
                    for v in getattr(part, 'vehicles', None) or []:
                        hours[id(v)] = each
                hours_cache[key] = hours
            return price * hours_cache[key].get(id(vehicle), 0.0)

        if only_trainset is not None:
            return int(round(_cost(only_trainset, idle_runs_all_year=True)))
        if player is None:
            return 0
        # Every vehicle running on the player's lines: trainsets, buses and boats alike.
        total = 0.0
        for line_name in (player.get_line_names() or []):
            line = map_lines.get(line_name)
            for v in (getattr(line, 'vehicles', None) or []) if line is not None else []:
                total += _cost(v, line)
        return int(round(total)) if total else 0

    def calc_taxes(self, player: Player, current_year: int, player_profit: int = 0):
        """Calculate taxes for a player: (wealth tax, property tax, income tax). All three are
        tiered. Government composition affects the property tax multiplier.
        player_profit: the year's line profit; the income tax rate of it (nothing on a loss)."""
        from inflation_utils import get_inflation_factor
        from game_presets import RECURRING_COST_LEVEL
        BASE_PROPERTY_TAX_PER_LINE = 100 * RECURRING_COST_LEVEL
        BASE_PROPERTY_TAX_PER_TRAINSET = 20 * RECURRING_COST_LEVEL
        rates = self.tax_rates()

        from game_presets import TAX_EXTRA_GROWTH_PER_YEAR
        inflation_factor = get_inflation_factor(current_year, max_factor=5.5)
        # Taxes grow a little faster than inflation.
        try:
            start_year = int(self.get_timeline_start_year()) if hasattr(self, 'get_timeline_start_year') else 1830
        except Exception:
            start_year = 1830
        inflation_factor *= (1.0 + TAX_EXTRA_GROWTH_PER_YEAR) ** max(0, int(current_year) - start_year)
        num_lines = len(player.get_line_names()) if player.get_line_names() else 0
        num_trainsets = len(player.get_trainsets()) if player.get_trainsets() else 0
        property_tax = int((BASE_PROPERTY_TAX_PER_LINE * self.property_tax_line_units(num_lines)
                            * self.property_tax_population_factor(player)
                            + BASE_PROPERTY_TAX_PER_TRAINSET * self.property_tax_vehicle_units(num_trainsets))
                           * inflation_factor)

        player_id = player.get_player_id()
        gov = self.get_government()
        if gov:
            tax_mult = gov.get_tax_multiplier(player_id)
            property_tax = int(property_tax * tax_mult)

        # Annual government laws: tax bills (favorable/unfavorable to agencies)
        laws = getattr(self, '_government_laws', {})
        tax_modifiers = laws.get('tax_modifiers', {})
        if player_id in tax_modifiers:
            property_tax = int(property_tax * tax_modifiers[player_id])

        # Wealth and income tax: their own rates (the wealth tax laws, the government's stance);
        # tax breaks and audits apply to them as to the property tax (worked out at the end).
        income_factor = 1.0

        # Lobby tax break: one-time half taxes for this player this year
        if getattr(self, '_lobby_tax_break_year', None) == current_year and getattr(self, '_lobby_tax_break_player', None) == player:
            property_tax = property_tax // 2
            income_factor *= 0.5
            setattr(self, '_lobby_tax_break_player', None)
            setattr(self, '_lobby_tax_break_year', None)
        # Tax audit: all taxes a little higher (TAX_AUDIT_INCREASE, less for lawyers) for its years.
        audit = 1.0 + self.tax_audit_increase(player, current_year)
        property_tax = int(property_tax * audit)
        income_factor *= audit

        # The property tax laws (from 1840): each one raises the property tax for good (compounding).
        property_tax = int(property_tax * self.property_tax_law_factor(player_id))
        # Permanent laws: reduce property tax by 15% (lasts forever)
        permanent_reduction = getattr(self, '_permanent_property_tax_reduction', set())
        if player_id in permanent_reduction:
            property_tax = int(property_tax * 0.85)

        # Permanent laws: increase property tax by 15% (lasts forever)
        permanent_increase = getattr(self, '_permanent_property_tax_increase', set())
        if player_id in permanent_increase:
            property_tax = int(property_tax * 1.15)

        # The property tax is the tax multiplier times the rates above (game setting).
        property_tax = int(property_tax * rates['tax_multiplier'])
        # Early years pay only part of the property tax, eased in like the income tax.
        property_tax = int(property_tax * self.income_tax_ramp_share(current_year))
        income_tax = max(0, int(self.tiered_income_tax(max(0, int(player_profit or 0)), current_year, player)
                                * income_factor))
        wealth_tax = max(0, int(self.tiered_wealth_tax(self.company_wealth(player), current_year, player)
                                * income_factor))
        return wealth_tax, property_tax, income_tax

    @staticmethod
    def _tier_units(count: int, tiers) -> float:
        """``count`` items priced by tiers ((from the Nth, share of the base rate), lowest first)."""
        count = max(0, int(count or 0))
        tiers = sorted(tiers)
        units = 0.0
        for i, (start, share) in enumerate(tiers):
            end = tiers[i + 1][0] - 1 if i + 1 < len(tiers) else count
            if count < start:
                break
            units += (min(count, end) - start + 1) * float(share)
        return units

    def property_tax_line_units(self, num_lines: int) -> float:
        """Lines counted at their tier's share of the per-line property tax (PROPERTY_TAX_LINE_TIERS)."""
        from game_presets import PROPERTY_TAX_LINE_TIERS
        return self._tier_units(num_lines, PROPERTY_TAX_LINE_TIERS)

    def property_tax_population_factor(self, player: Player) -> float:
        """How the people who live along the company's lines now change its property tax on them: the
        average over its lines of game_presets.property_tax_population_factor."""
        from game_presets import property_tax_population_factor
        game_map = self.get_map()
        lines = (game_map.get_lines_by_name() or {}) if game_map is not None else {}
        own = [lines[name] for name in player.get_line_names() or [] if name in lines]
        if not own:
            return 1.0
        return sum(property_tax_population_factor(game_map.average_population_along(line.get_route()))
                   for line in own) / len(own)

    def property_tax_vehicle_units(self, num_vehicles: int) -> float:
        """Vehicles counted at their tier's share of the per-vehicle property tax."""
        from game_presets import PROPERTY_TAX_VEHICLE_TIERS
        return self._tier_units(num_vehicles, PROPERTY_TAX_VEHICLE_TIERS)

    @staticmethod
    def company_wealth(player) -> int:
        """What the wealth tax is charged on: cash less what is still owed on loans (at least 0)."""
        try:
            from loans import total_debt
            debt = total_debt(player)
        except Exception:
            debt = 0
        return max(0, int(player.get_money()) - int(debt))

    def wealth_tax_laws_for(self, player=None) -> int:
        """Net wealth tax laws for every company and for this one (raises less cuts, never below 0)."""
        laws = int(getattr(self, '_wealth_tax_global_laws', 0) or 0)
        if player is not None:
            laws += int((getattr(self, '_wealth_tax_laws', None) or {}).get(player.get_player_id(), 0))
        return max(0, laws)

    def wealth_tax_rate(self, player=None) -> float:
        """The company's lowest-tier wealth tax rate: WEALTH_TAX_BASE_RATE plus WEALTH_TAX_LAW_STEP
        for each net wealth tax law, at most WEALTH_TAX_MAX_RATE."""
        from game_presets import WEALTH_TAX_BASE_RATE, WEALTH_TAX_LAW_STEP, WEALTH_TAX_MAX_RATE, WEALTH_TAX_MIN_RATE
        rate = float(WEALTH_TAX_BASE_RATE) + float(WEALTH_TAX_LAW_STEP) * self.wealth_tax_laws_for(player)
        return max(float(WEALTH_TAX_MIN_RATE), min(float(WEALTH_TAX_MAX_RATE), rate))

    def wealth_tax_brackets(self, year: int, player=None) -> list:
        """This year's wealth tax brackets: [(wealth from, in this year's dollars; marginal rate)]:
        each tier's base rate plus the company's net laws (WEALTH_TAX_LAW_STEP each), at most
        WEALTH_TAX_MAX_MARGINAL_RATE."""
        from game_presets import WEALTH_TAX_BRACKETS, WEALTH_TAX_LAW_STEP, WEALTH_TAX_MAX_MARGINAL_RATE
        from inflation_utils import get_inflation_factor
        inflation = get_inflation_factor(int(year), max_factor=5.5)
        extra = float(WEALTH_TAX_LAW_STEP) * self.wealth_tax_laws_for(player)
        return [(float(edge) * inflation, max(0.0, min(float(WEALTH_TAX_MAX_MARGINAL_RATE), float(base) + extra)))
                for edge, base in sorted(WEALTH_TAX_BRACKETS)]

    def tiered_wealth_tax(self, wealth: float, year: int, player=None) -> float:
        """Wealth tax on ``wealth`` in ``year``: each slice taxed at its bracket's rate."""
        wealth = max(0.0, float(wealth or 0))
        brackets = self.wealth_tax_brackets(year, player)
        tax = 0.0
        for i, (low, rate) in enumerate(brackets):
            high = brackets[i + 1][0] if i + 1 < len(brackets) else float('inf')
            if wealth <= low:
                break
            tax += (min(wealth, high) - low) * rate
        return tax

    def _wealth_tax_law_count_bounds(self) -> tuple:
        """(fewest, most) net laws that keep a rate between WEALTH_TAX_MIN_RATE and _MAX_RATE."""
        import math
        from game_presets import WEALTH_TAX_BASE_RATE, WEALTH_TAX_LAW_STEP, WEALTH_TAX_MAX_RATE, WEALTH_TAX_MIN_RATE
        step = float(WEALTH_TAX_LAW_STEP)
        low = math.ceil((float(WEALTH_TAX_MIN_RATE) - float(WEALTH_TAX_BASE_RATE)) / step - 1e-9)
        high = math.floor((float(WEALTH_TAX_MAX_RATE) - float(WEALTH_TAX_BASE_RATE)) / step + 1e-9)
        return low, high

    def add_wealth_tax_law(self, player_ids, step: int = 1) -> list:
        """A wealth tax law for ``player_ids``: +1 law each (step -1 for a cut). A cut never takes a
        company's rate below WEALTH_TAX_MIN_RATE, nor a raise above WEALTH_TAX_MAX_RATE (that
        company's law then changes nothing). Returns the ids whose rate changed."""
        low, high = self._wealth_tax_law_count_bounds()
        glob = int(getattr(self, '_wealth_tax_global_laws', 0) or 0)
        laws = dict(getattr(self, '_wealth_tax_laws', None) or {})
        changed = []
        for pid in player_ids or []:
            own = int(laws.get(pid, 0))
            if low <= glob + own + int(step) <= high:
                laws[pid] = own + int(step)
                changed.append(pid)
        self._wealth_tax_laws = laws
        return changed

    def add_global_wealth_tax_law(self, step: int = 1) -> bool:
        """A wealth tax law for every company (step -1 for a cut). Each company's rate moves one
        step, but never below WEALTH_TAX_MIN_RATE nor above WEALTH_TAX_MAX_RATE. Returns True if
        any rate changed."""
        low, high = self._wealth_tax_law_count_bounds()
        glob = int(getattr(self, '_wealth_tax_global_laws', 0) or 0)
        new_glob = max(low, min(high, glob + int(step)))
        laws = dict(getattr(self, '_wealth_tax_laws', None) or {})
        changed = new_glob != glob
        for pid, own in list(laws.items()):
            total = glob + int(own)
            new_total = max(low, min(high, total + int(step)))
            changed = changed or new_total != total
            laws[pid] = new_total - new_glob
        self._wealth_tax_global_laws = new_glob
        self._wealth_tax_laws = laws
        return changed

    def income_tax_brackets(self, year: int, player=None) -> list:
        """This year's income tax brackets: [(profit from, in this year's dollars; marginal rate)],
        lowest first. The edges are INCOME_TAX_BRACKETS's 1830 amounts times inflation and times
        the government's stance (income_tax_bracket_scale); each rate is the bracket's share of
        income_tax_rate, at most INCOME_TAX_MAX_MARGINAL_RATE."""
        from game_presets import INCOME_TAX_BRACKETS, INCOME_TAX_MAX_MARGINAL_RATE
        from inflation_utils import get_inflation_factor
        inflation = get_inflation_factor(int(year), max_factor=5.5) * self.income_tax_bracket_scale(player)
        rate = self.income_tax_rate(year, player)
        return [(float(edge) * inflation, max(0.0, min(float(INCOME_TAX_MAX_MARGINAL_RATE), rate * float(share))))
                for edge, share in sorted(INCOME_TAX_BRACKETS)]

    def tiered_income_tax(self, profit: float, year: int, player=None) -> float:
        """Income tax on ``profit`` in ``year``: each slice taxed at its bracket's rate."""
        profit = max(0.0, float(profit or 0))
        brackets = self.income_tax_brackets(year, player)
        tax = 0.0
        for i, (low, rate) in enumerate(brackets):
            high = brackets[i + 1][0] if i + 1 < len(brackets) else float('inf')
            if profit <= low:
                break
            tax += (min(profit, high) - low) * rate
        return tax

    def add_property_tax_law(self, player_ids) -> None:
        """A property tax law passed against ``player_ids``: one more each (the factor stops at
        PROPERTY_TAX_LAW_MAX_FACTOR)."""
        import math
        from game_presets import PROPERTY_TAX_LAW_MAX_FACTOR, PROPERTY_TAX_LAW_RAISE
        cap = int(math.floor(math.log(float(PROPERTY_TAX_LAW_MAX_FACTOR)) / math.log(1.0 + float(PROPERTY_TAX_LAW_RAISE)) + 1e-9))
        laws = dict(getattr(self, '_property_tax_laws', None) or {})
        for pid in player_ids or []:
            laws[pid] = min(cap, int(laws.get(pid, 0)) + 1)
        self._property_tax_laws = laws

    def property_tax_law_factor(self, player_id) -> float:
        """How much the property tax laws multiply a company's property tax."""
        from game_presets import PROPERTY_TAX_LAW_MAX_FACTOR, PROPERTY_TAX_LAW_RAISE
        count = int((getattr(self, '_property_tax_laws', None) or {}).get(player_id, 0))
        return min(float(PROPERTY_TAX_LAW_MAX_FACTOR), (1.0 + float(PROPERTY_TAX_LAW_RAISE)) ** count)

    def tax_audit_increase(self, player, year: int) -> float:
        """How much an audit raises ``player``'s taxes in ``year`` (0 when not audited):
        TAX_AUDIT_INCREASE less TAX_AUDIT_REDUCTION_PER_LAWYER per lawyer, at least
        TAX_AUDIT_MIN_INCREASE."""
        start = getattr(player, 'tax_audit_from', None)
        end = getattr(player, 'tax_audit_until', None)
        if start is None or end is None or not (int(start) <= int(year) <= int(end)):
            return 0.0
        from game_presets import TAX_AUDIT_INCREASE, TAX_AUDIT_MIN_INCREASE, TAX_AUDIT_REDUCTION_PER_LAWYER
        try:
            lawyers = int(player.get_lawyer_count() or 0)
        except Exception:
            lawyers = 0
        return max(TAX_AUDIT_MIN_INCREASE, TAX_AUDIT_INCREASE - TAX_AUDIT_REDUCTION_PER_LAWYER * lawyers)

    def tax_rates(self) -> dict:
        """This game's tax rates (game settings; defaults from game_presets): the poll and
        property tax multiplier, and the income tax's starting rate, yearly rise, when it starts
        rising and its full rates (favoured / unfavoured by the government)."""
        import game_presets
        d = self.__dict__
        return {
            'tax_multiplier': float(d.get('tax_multiplier', game_presets.TAX_MULTIPLIER)),
            'income_tax_full_rate_favored': float(d.get('income_tax_full_rate_favored', game_presets.INCOME_TAX_FULL_RATE_FAVORED)),
            'income_tax_full_rate_unfavored': float(d.get('income_tax_full_rate_unfavored', game_presets.INCOME_TAX_FULL_RATE_UNFAVORED)),
        }

    def income_tax_full_rate(self, player=None) -> float:
        """A company's full income tax rate: the favoured rate with all the government's influence
        for it, the unfavoured rate with all against it, in proportion between (halfway with no
        government or no player)."""
        rates = self.tax_rates()
        low, high = rates['income_tax_full_rate_favored'], rates['income_tax_full_rate_unfavored']
        return high - (high - low) * self.government_favor_share(player)

    def government_favor_share(self, player=None) -> float:
        """Share of the National Congress's influence over ``player`` that is for it: 1 all for,
        0 all against, 0.5 when even (or with no government or no player)."""
        gov = self.get_government()
        if gov is None or player is None:
            return 0.5
        try:
            pid = player.get_player_id()
            state = gov.influence_state(pid)
            known = self.__dict__.get('_favor_share_known')
            if known is None or known[0] != state[1:]:      # (asked for with every tax sum)
                known = self._favor_share_known = (state[1:], {})
            if state[0] in known[1]:
                return known[1][state[0]]
            fav = float(gov.get_favorable_influence(pid) or 0)
            unf = float(gov.get_unfavorable_influence(pid) or 0)
        except Exception:
            return 0.5
        share = known[1][state[0]] = fav / (fav + unf) if fav + unf > 0 else 0.5
        return share

    def income_tax_bracket_scale(self, player=None) -> float:
        """How far the government's stance moves ``player``'s income tax tier edges:
        INCOME_TAX_BRACKET_SCALE_FAVORED when fully favoured, ..._UNFAVORED when fully opposed,
        geometric in between (x1 when even)."""
        from game_presets import INCOME_TAX_BRACKET_SCALE_FAVORED, INCOME_TAX_BRACKET_SCALE_UNFAVORED
        share = self.government_favor_share(player)
        lo, hi = float(INCOME_TAX_BRACKET_SCALE_UNFAVORED), float(INCOME_TAX_BRACKET_SCALE_FAVORED)
        if lo <= 0 or hi <= 0:
            return 1.0
        return lo * (hi / lo) ** share

    def income_tax_rate(self, year: int, player=None) -> float:
        """The income tax rate in ``year``: the company's full rate (income_tax_full_rate) times
        the early years' share (income_tax_ramp_share), which scales every tier alike."""
        return max(0.0, self.income_tax_full_rate(player) * self.income_tax_ramp_share(year))

    @staticmethod
    def income_tax_ramp_share(year: int) -> float:
        """Share of each income tax tier's rate (and of the property tax) charged in ``year``:
        INCOME_TAX_EARLY_SHARE in INCOME_TAX_RAMP_START_YEAR (and before), rising evenly to 1 by
        INCOME_TAX_FULL_YEAR."""
        from game_presets import INCOME_TAX_EARLY_SHARE, INCOME_TAX_FULL_YEAR, INCOME_TAX_RAMP_START_YEAR
        start, full = int(INCOME_TAX_RAMP_START_YEAR), int(INCOME_TAX_FULL_YEAR)
        early = max(0.0, min(1.0, float(INCOME_TAX_EARLY_SHARE)))
        if full <= start or int(year) >= full:
            return 1.0
        t = max(0.0, (int(year) - start) / float(full - start))
        return early + (1.0 - early) * t

    def calc_worker_costs(self, player: Player, current_year: int, advance: bool = True):
        """Calculate worker costs; at the year end (``advance``) also advance worker rentals
        (new demands, strikes). Returns (cost, is_on_strike).
        Eliminated players: return (0, False) and do not advance strike state."""
        from worker import ENGINEER, CONSTRUCTION_WORKER
        if player.is_player_eliminated():
            return 0, False
        worker_costs = 0
        is_on_strike = False
        if advance:
            self.sync_worker_demands(player)
        engineer_rental = player.get_worker_rental(ENGINEER.name)
        
        if engineer_rental:
            if advance:
                engineer_rental.advance_turn(current_year)
            is_on_strike = engineer_rental.is_on_strike()
            worker_costs += engineer_rental.get_yearly_cost(current_year)
        
        construction_rental = player.get_worker_rental(CONSTRUCTION_WORKER.name)
        if construction_rental:
            if advance:
                construction_rental.advance_turn(current_year)
            worker_costs += construction_rental.get_yearly_cost(current_year)
        if advance:
            # Maintenance workers and lawyers are warned too, and strike the same way (only
            # their strikes advance here: no yearly pay is charged for them).
            from worker import MAINTENANCE_WORKER, LAWYER
            for worker_type in (MAINTENANCE_WORKER, LAWYER):
                rental = player.get_worker_rental(worker_type.name)
                if rental:
                    rental.advance_turn(current_year)
        
        return worker_costs, is_on_strike
    
    @staticmethod
    def sync_worker_demands(player) -> None:
        """Every rented worker type of the company asks at least its pay floor (worker
        protection laws raise it; see Operations.raise_worker_pay_floor)."""
        floor = player.get_worker_pay_floor() if hasattr(player, 'get_worker_pay_floor') else 1.0
        for rental in (getattr(player, 'worker_rentals', None) or {}).values():
            if rental is not None:
                rental.demanded_multiplier = floor

    def get_strike_warnings(self, current_year: int):
        """Strike warnings for every company paying a worker type less than the least its workers
        accept (marks the warning: a strike can only start at a later year end)."""
        warnings = []
        for player in self.players:
            if player.is_player_eliminated():
                continue
            self.sync_worker_demands(player)
            worker_types = [ENGINEER, CONSTRUCTION_WORKER, MAINTENANCE_WORKER, LAWYER]
            for worker_type in worker_types:
                worker_rental = player.get_worker_rental(worker_type.name)
                if worker_rental and not worker_rental.is_underpaid():
                    worker_rental.strike_warned_year = None   # paid enough since an earlier warning
                if worker_rental and worker_rental.will_strike_next_turn(current_year):
                    if getattr(worker_rental, 'strike_warned_year', None) is None:
                        worker_rental.strike_warned_year = current_year
                    current_multiplier = worker_rental.get_salary_multiplier()
                    warnings.append({
                        'player': player,
                        'message': (
                            f"{player.get_name()}: {worker_rental.quantity} {worker_type.name}s are threatening to strike!\n"
                            f"Current salary: {current_multiplier:.2f}x; worker protection laws mean they now accept "
                            f"no less than {worker_rental.demanded_multiplier:.2f}x.\n"
                            f"Raise their salary in the Workers tab within a year to prevent a strike."
                        )
                    })
        return warnings
    
    def population_growth_since_start(self) -> float:
        """How many times the map's starting population lives there now (at least 1)."""
        history = getattr(self, 'economy_history', None) or {}
        start = float((history.get(min(history)) or {}).get('population', 0) or 0) if history else 0.0
        game_map = self.get_map()
        now = float(sum((getattr(game_map, 'population', None) or {}).values()))
        return max(1.0, now / start) if start > 0 else 1.0

    def process_end_of_year(self, current_year: int):
        """Process end of year operations: replenish supplies, generate excuses, etc."""
        import random
        from game_presets import (CONSTRUCTION_WORKERS_LEFT_PER_COMPANY, CONSTRUCTION_WORKERS_NEW_PER_YEAR,
                                  ENGINEERS_NEW_PER_YEAR, MAINTENANCE_WORKERS_LEFT_PER_COMPANY,
                                  MAINTENANCE_WORKERS_NEW_PER_YEAR)
        from worker import ENGINEER
        from lawsuit import LAWSUIT_EXCUSES
        
        # New engineers come from the city's people: as many times more as it has grown.
        growth = self.population_growth_since_start()
        base_replenishment = random.randint(*ENGINEERS_NEW_PER_YEAR) * growth
        replenishment = int(round(base_replenishment * self.worker_replenishment_rate))
        self.marketplace.add_worker_supply(ENGINEER.name, replenishment)
        
        base_construction_replenishment = random.randint(*CONSTRUCTION_WORKERS_NEW_PER_YEAR) * growth
        construction_replenishment = int(round(base_construction_replenishment * self.worker_replenishment_rate))
        self.marketplace.add_worker_supply(CONSTRUCTION_WORKER.name, construction_replenishment)
        # (never so few that a company cannot start building)
        least = CONSTRUCTION_WORKERS_LEFT_PER_COMPANY * sum(
            1 for p in self.players if not p.is_player_eliminated())
        if self.marketplace.get_worker_supply(CONSTRUCTION_WORKER.name) < least:
            self.marketplace.set_worker_supply(CONSTRUCTION_WORKER.name, least)

        base_maintenance_replenishment = random.randint(*MAINTENANCE_WORKERS_NEW_PER_YEAR) * growth
        self.marketplace.add_worker_supply(
            MAINTENANCE_WORKER.name, int(round(base_maintenance_replenishment * self.worker_replenishment_rate)))
        # (enough to bring every company still playing up to a small crew)
        rentals = [p.get_worker_rental(MAINTENANCE_WORKER.name) for p in self.players if not p.is_player_eliminated()]
        least = sum(max(0, MAINTENANCE_WORKERS_LEFT_PER_COMPANY - (int(r.quantity) if r else 0)) for r in rentals)
        if self.marketplace.get_worker_supply(MAINTENANCE_WORKER.name) < least:
            self.marketplace.set_worker_supply(MAINTENANCE_WORKER.name, least)
      
        import lawsuit_causes
        for player in self.players:
            if not player.is_player_eliminated() and random.random() < 0.1:
                # Noise and environmental excuses need a real cause (lawsuit_causes).
                excuse = lawsuit_causes.random_excuse(self.get_map(), [player], current_year)
                if excuse is not None:
                    player.add_lawsuit_excuse(excuse)
        # Complaints from what a company's lines do (steam engines through crowded areas, ...).
        self.last_conduct_complaints = lawsuit_causes.add_conduct_complaints(
            self.get_map(), self.players, current_year)
        
        base_chance = 0.10
        max_chance = 0.90
        year_range = 2050 - 1830
        # Make refresh faster later in game - exponential increase after 1900
        if current_year >= 1900:
            # After 1900, refresh chance increases exponentially
            years_since_1900 = current_year - 1900
            # Exponential growth: base_chance * (1.05 ^ years_since_1900)
            # This makes refresh much more frequent in later years
            exponential_factor = 1.05 ** (years_since_1900 / 10.0)  # Every 10 years = 1.05x multiplier
            replenishment_chance = base_chance * exponential_factor
            # Cap at 95% chance (almost always refresh)
            replenishment_chance = min(0.95, replenishment_chance)
        else:
            # Before 1900, use linear progression
            replenishment_chance = base_chance + (current_year - 1830) / year_range * (max_chance - base_chance)
            replenishment_chance = min(max_chance, max(base_chance, replenishment_chance))
        
        if random.random() < replenishment_chance:
            self.marketplace.generate_trainsets_based_on_discoveries(current_year)
    
    def detach_trainset_from_lines(self, trainset) -> None:
        """Take a trainset off every line it runs on (whatever its own assignment says) and mark
        it unassigned, so a train never keeps running on a line once it is sold or unassigned."""
        game_map = self.get_map()
        for line in (game_map.get_lines_by_name() or {}).values() if game_map is not None else ():
            vehicles = getattr(line, 'vehicles', None)
            if vehicles and any(v is trainset for v in vehicles):
                line.vehicles = [v for v in vehicles if v is not trainset]
                # No timetable faster than the trains left can run.
                if hasattr(line, 'set_schedule_frequency'):
                    for period in ('peak', 'off_peak', 'night'):
                        line.set_schedule_frequency(period, float(line.schedule.get(period, 0) or 0))
        trainset.assign_to_line(None)

    def split_shared_vehicles(self, player: Player) -> int:
        """Give the company its own copy of any vehicle listed more than once in its fleet (games
        where every purchase from one listing handed over the same object). Returns copies made."""
        import copy
        made = 0
        for attr in ('trainsets', 'locomotives', 'railcars', 'buses', 'ferries'):
            items = getattr(player, attr, None)
            if not items:
                continue
            seen = set()
            for i, v in enumerate(items):
                if id(v) in seen:
                    dup = copy.deepcopy(v)
                    if hasattr(dup, 'assign_to_line'):
                        dup.assign_to_line(None)   # the copy waits in the yard
                    items[i] = dup
                    made += 1
                seen.add(id(items[i]))
        return made

    def drop_unowned_trainsets_from_lines(self, player: Player) -> int:
        """Take off the company's lines any trainset it does not own (one sold or lost
        elsewhere must not keep running), and any trainset on a bus or ferry line (they run only
        buses and boats). Returns how many were removed."""
        from vehicle import Trainset
        from line import Bus as BusLine, Ferry as FerryLine
        game_map = self.get_map()
        if game_map is None:
            return 0
        owned = {id(t) for t in (player.get_trainsets() or [])}
        lines = game_map.get_lines_by_name() or {}
        removed = 0
        for name in list(player.get_line_names() or []):
            line = lines.get(name)
            for v in list(getattr(line, 'vehicles', None) or []):
                if isinstance(v, Trainset) and (id(v) not in owned or isinstance(line, (BusLine, FerryLine))):
                    self.detach_trainset_from_lines(v)
                    removed += 1
        return removed

    def check_and_unassign_trainsets_for_engineers(self, player: Player, current_year: int):
        """Check if player has enough engineers and unassign trainsets if needed"""
        self.split_shared_vehicles(player)
        self.drop_unowned_trainsets_from_lines(player)
        from worker import ENGINEER
        engineer_rental = player.get_worker_rental(ENGINEER.name)
        
        if engineer_rental is None or not engineer_rental.is_on_strike():   # none rented = 0 engineers
            assigned_count = player.get_assigned_trainsets_count()
            engineer_count = player.get_engineer_count()
            
            if assigned_count > engineer_count:
                # Trains picked at random come off their lines until each left has an engineer.
                import random
                assigned_trainsets = list(player.get_assigned_trainsets())
                excess = assigned_count - engineer_count
                for ts in random.sample(assigned_trainsets, min(excess, len(assigned_trainsets))):
                    self.detach_trainset_from_lines(ts)
        elif engineer_rental and engineer_rental.is_on_strike():
            # Unassign all trainsets if workers are on strike
            assigned_trainsets = player.get_assigned_trainsets()
            for ts in assigned_trainsets:
                self.detach_trainset_from_lines(ts)
    
    def check_and_eliminate_player(
        self, player: Player, balance_before: int = None, net_change: int = None,
    ):
        """Eliminate only when cash is strictly negative after a net change. Exactly $0 is solvent.
        When balance_before and net_change are given, use their sum instead of player.money
        (avoids elimination on intermediate negatives during multi-step transactions)."""
        if balance_before is not None and net_change is not None:
            final_balance = int(balance_before) + int(net_change)
        else:
            final_balance = player.get_money()
        if final_balance < 0 and not player.is_player_eliminated():
            self.eliminate_player(player)
            return True
        return False
    
    def get_newly_available_vehicles(self, old_year: int, new_year: int):
        """Return list of (vehicle_name, year_introduced) for vehicles that became available between old_year and new_year"""
        from vehicle_presets import get_vehicle_registry
        
        registry = get_vehicle_registry()
        newly_available = []
        for vehicles_by_year in (
            registry.get_locomotives_by_year(),
            registry.get_railcars_by_year(),
            registry.get_ferries_by_year(),
            registry.get_buses_by_year(),
        ):
            for vehicle, year in vehicles_by_year:
                if year and old_year < year <= new_year:
                    newly_available.append((vehicle.name, year))
        
        return newly_available
    
    def _lawsuit_protection_skip_player_id(self, current_year: int):
        """Player id exempt from agency lawsuits this year (lobby pass-law / area protection)."""
        until = getattr(self, '_lobby_pass_law_until_year', None)
        if until is not None and current_year > until:
            setattr(self, '_lobby_pass_law_player', None)
            setattr(self, '_lobby_pass_law_until_year', None)
            return None
        if until is not None and current_year <= until:
            skip_player = getattr(self, '_lobby_pass_law_player', None)
            if skip_player is not None:
                return skip_player.get_player_id()
        return None

    def agency_suit_damages(self, player, current_year: int) -> int:
        """What a company pays when it loses an agency lawsuit over an excuse:
        AGENCY_SUIT_DAMAGES_BASE (inflated) plus AGENCY_SUIT_WEALTH_SHARE of its wealth, at most its cash."""
        from game_presets import AGENCY_SUIT_DAMAGES_BASE, AGENCY_SUIT_WEALTH_SHARE
        from inflation_utils import get_inflation_factor
        base = float(AGENCY_SUIT_DAMAGES_BASE) * get_inflation_factor(int(current_year), max_factor=5.5)
        share = max(0.0, float(self.company_wealth(player))) * float(AGENCY_SUIT_WEALTH_SHARE)
        return int(min(base + share, max(0, int(player.get_money()))))

    def prosecute_excuse_with_agency(self, agency, player, excuse, current_year: int):
        """Resolve one agency lawsuit for a specific excuse. Returns result dict."""
        player_id = player.get_player_id()
        laws = getattr(self, '_government_laws', {})
        lawsuit_target = laws.get('lawsuit_target', [])
        agency_lawyers = agency.get_lawyers()
        player_lawyers = self._get_player_available_lawyer_count(player)
        if player_id in lawsuit_target:
            agency_lawyers += 2
        if agency_lawyers > player_lawyers:
            penalty = self.agency_suit_damages(player, current_year)
            player.deduct_money(penalty)
            player.remove_lawsuit_excuse(excuse)
            agency.reset_lawyers()
            setattr(self, '_last_lawsuit_loser_player_id', player_id)
            return {
                'agency': agency.name,
                'player': player.get_name(),
                'excuse': excuse.cause,
                'penalty': penalty,
                'agency_won': True,
            }
        player.remove_lawsuit_excuse(excuse)
        agency.reset_lawyers()
        setattr(self, '_last_lawsuit_loser_player_id', None)
        return {
            'agency': agency.name,
            'player': player.get_name(),
            'excuse': excuse.cause,
            'agency_won': False,
        }

    def check_agency_lawsuits(self, current_year: int):
        """Check for agency lawsuits (ruleset-defined agencies, e.g. NIMBYs, EPA)."""
        from agency import get_agencies
        agencies = get_agencies()
        setattr(self, '_last_lawsuit_loser_player_id', None)

        skip_player_id = self._lawsuit_protection_skip_player_id(current_year)

        laws = getattr(self, '_government_laws', {})
        lawsuit_protection = laws.get('lawsuit_protection', [])

        for agency in agencies:
            if not agency.is_active(current_year):
                continue

            for player in self.get_active_players():
                if skip_player_id is not None and player.get_player_id() == skip_player_id:
                    continue
                player_id = player.get_player_id()
                if player_id in lawsuit_protection:
                    continue
                excuses = player.get_lawsuit_excuses()
                available_excuses = agency.get_available_excuses(current_year)

                for excuse in excuses:
                    if excuse in available_excuses:
                        return self.prosecute_excuse_with_agency(agency, player, excuse, current_year)
        return None

    def check_leader_lawsuits(self, current_year: int):
        """The Neighborhood Association (agencies with targets_leader) sues the company that is
        winning: with NEIGHBORHOOD_ASSOCIATION_SUE_CHANCE a year, the company with the most wealth
        when it has at least NEIGHBORHOOD_ASSOCIATION_MIN_LEAD times the next richest's (two or more
        companies playing). Its lawyers face the company's free lawyers; if it has more, the
        company pays NEIGHBORHOOD_ASSOCIATION_DAMAGES_SHARE of its wealth (at least the inflated
        minimum, never more than its cash). Lawsuit protection (laws, lobbying) keeps it off.
        Returns a result dict like an agency lawsuit's, or None."""
        import random
        from agency import get_agencies
        from game_presets import (NEIGHBORHOOD_ASSOCIATION_DAMAGES_SHARE, NEIGHBORHOOD_ASSOCIATION_MIN_DAMAGES,
                                  NEIGHBORHOOD_ASSOCIATION_MIN_LEAD, NEIGHBORHOOD_ASSOCIATION_SUE_CHANCE)
        agencies = [a for a in get_agencies() if getattr(a, 'targets_leader', False) and a.is_active(current_year)]
        players = [p for p in self.get_active_players() if not getattr(p, 'is_public_ta', False)]
        if not agencies or len(players) < 2:
            return None
        ranked = sorted(players, key=lambda p: -self.company_wealth(p))
        leader, runner_up = ranked[0], ranked[1]
        lead_wealth = self.company_wealth(leader)
        if lead_wealth <= 0 or lead_wealth < NEIGHBORHOOD_ASSOCIATION_MIN_LEAD * self.company_wealth(runner_up):
            return None
        agency = agencies[0]
        if random.random() >= NEIGHBORHOOD_ASSOCIATION_SUE_CHANCE:
            return None
        pid = leader.get_player_id()
        if pid == self._lawsuit_protection_skip_player_id(current_year):
            return None
        if pid in (getattr(self, '_government_laws', {}) or {}).get('lawsuit_protection', []):
            return None
        agency_lawyers = agency.get_lawyers()
        if pid in (getattr(self, '_government_laws', {}) or {}).get('lawsuit_target', []):
            agency_lawyers += 2
        company_lawyers = self._get_player_available_lawyer_count(leader)
        agency.reset_lawyers()
        result = {'agency': agency.name, 'player': leader.get_name(), 'excuse': 'its network\'s noise and crowds',
                  'agency_lawyers': agency_lawyers, 'company_lawyers': company_lawyers}
        if agency_lawyers > company_lawyers:
            from inflation_utils import get_inflation_factor
            minimum = int(NEIGHBORHOOD_ASSOCIATION_MIN_DAMAGES * get_inflation_factor(int(current_year), max_factor=5.5))
            damages = max(minimum, int(lead_wealth * NEIGHBORHOOD_ASSOCIATION_DAMAGES_SHARE))
            damages = min(damages, max(0, int(leader.get_money())))
            leader.deduct_money(damages)
            result.update(agency_won=True, penalty=damages)
        else:
            result.update(agency_won=False)
        return result

    def apply_lobby_effects(self, current_year: int) -> None:
        """Apply multi-year lobby effects (e.g. government attack penalty)."""
        if getattr(self, '_lobby_gov_attack_year', None) == current_year:
            targets = getattr(self, '_lobby_gov_attack_targets', None) or (
                [getattr(self, '_lobby_gov_attack_target', None)] if getattr(self, '_lobby_gov_attack_target', None) is not None else [])
            penalty = getattr(self, '_lobby_gov_attack_penalty', 0)
            from game_presets import GOV_ATTACK_MAX_SHARE_OF_MONEY
            for target in targets:
                if target is not None and penalty and not target.is_player_eliminated():
                    cap = int(max(0, target.get_money()) * GOV_ATTACK_MAX_SHARE_OF_MONEY)
                    fine = min(int(penalty), cap)
                    if fine > 0:
                        target.deduct_money(fine)
            setattr(self, '_lobby_gov_attack_targets', None)
            setattr(self, '_lobby_gov_attack_target', None)
            setattr(self, '_lobby_gov_attack_penalty', None)
            setattr(self, '_lobby_gov_attack_year', None)

    def __setstate__(self, state):
        self.__dict__.update(state)
        if not isinstance(getattr(self, 'build_queue', None), list):
            self.build_queue = []
    
    def __repr__(self):
        return f"Game(year={self.get_year()}, players={len(self.players)}, is_playing={self.is_playing})"
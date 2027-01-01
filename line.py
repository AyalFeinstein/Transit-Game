from game_presets import BUS_LINE_BASE_QUALITY, FERRY_LINE_BASE_QUALITY, TRAIN_LINE_BASE_QUALITY
from grid import GridPoint
from player import Player
from vehicle import Trainset
from typing import Optional
import math


def vehicle_fuel_name(vehicle):
    """The fuel a vehicle (trainset, bus or boat) burns, by name (None: none)."""
    loco = getattr(vehicle, 'locomotive', None)
    fuel = getattr(loco if loco is not None else vehicle, 'fuel', None)
    if fuel is None:
        return None
    return fuel if isinstance(fuel, str) else getattr(fuel, 'name', None)


def vehicle_fuel_price_per_hour(vehicle, prices: dict) -> float:
    """What one train-hour of ``vehicle``'s fuel costs at ``prices`` ({fuel: per train-hour})."""
    return float(prices.get(vehicle_fuel_name(vehicle), 0) or 0)


def vehicle_train_hour_price(vehicle, prices: dict, flat_rate: float) -> float:
    """What one train-hour of ``vehicle`` costs: its fuel at ``prices`` plus ``flat_rate`` (crew
    and upkeep, game_presets.train_hour_flat_rate), plus RUNNING_COST_SHARE_PER_CAR of that for
    each car attached to a trainset."""
    from game_presets import RUNNING_COST_SHARE_PER_CAR
    base = vehicle_fuel_price_per_hour(vehicle, prices) + float(flat_rate or 0)
    cars = len(getattr(vehicle, 'cars', None) or [])
    return base * (1.0 + RUNNING_COST_SHARE_PER_CAR * cars)


_ROUTE_LENGTHS: dict = {}   # id of a route -> (its points, its length in grid units)


class RightOfWay:
    def __init__(self,
                 name: str,
                 object_id: int,
                 route: list = []):
        self.route = route
        self.name = name
        self.object_id = object_id

    def get_route(self):
        return self.route

    def get_object_id(self):
        return self.object_id

    def get_name(self):
        return self.name

    def __len__(self):
        return len(self.route)

    def rename(self,
               new_name: str):
        self.name = new_name

    def extend_route_from_beginning(self,
                              additional_points: list[GridPoint]):
        # Clicks are in outward order (first adjacent to route start); prepend reversed.
        pts = list(reversed(additional_points or []))
        if pts and self.route:
            last_pt = pts[-1]
            first_route = self.route[0]
            if (hasattr(last_pt, '__len__') and hasattr(first_route, '__len__') and
                len(last_pt) >= 2 and len(first_route) >= 2 and
                abs(float(last_pt[0]) - float(first_route[0])) < 0.01 and
                abs(float(last_pt[1]) - float(first_route[1])) < 0.01):
                pts = pts[:-1]
        self.route = pts + self.route

    def extend_route_from_end(self,
                              additional_points: list[GridPoint]):
        pts = list(additional_points or [])
        if pts and self.route:
            first = pts[0]
            last = self.route[-1]
            if (hasattr(first, '__len__') and hasattr(last, '__len__') and
                len(first) >= 2 and len(last) >= 2 and
                abs(float(first[0]) - float(last[0])) < 0.01 and
                abs(float(first[1]) - float(last[1])) < 0.01):
                pts = pts[1:]
            # Never auto-close the route by connecting the new tip back to the start.
            route_start = self.route[0]
            tip = pts[-1] if pts else None   # (an extension no longer than that adds nothing)
            if (hasattr(tip, '__len__') and hasattr(route_start, '__len__') and
                len(tip) >= 2 and len(route_start) >= 2 and
                abs(float(tip[0]) - float(route_start[0])) < 0.01 and
                abs(float(tip[1]) - float(route_start[1])) < 0.01 and
                (len(self.route) < 2 or not (
                    abs(float(tip[0]) - float(last[0])) < 0.01 and
                    abs(float(tip[1]) - float(last[1])) < 0.01))):
                pts = pts[:-1]
        self.route.extend(pts)

class Line(RightOfWay):
    # Quality before maintenance workers and vehicles add to it (ferry and bus lines have their own).
    base_quality = TRAIN_LINE_BASE_QUALITY
    # Its company's other lines' maintenance workers at the stations it shares with them
    # (Operations.spread_maintenance_workers).
    hub_workers = 0.0

    def __init__(self,
                 name,
                 object_id,
                 route,
                 owner: Optional[Player] = None,
                 vehicles: list[Trainset] = None,
                 fare: int = 10,
                 profit: int = 0,
                 has_third_rail: bool = False,
                 has_overhead_wire: bool = False,
                 stations: list = None,
                 elevation_levels: list = None):
        super().__init__(name,
                         object_id,
                         route)
        self.owner = owner
        self.has_third_rail = has_third_rail
        self.has_overhead_wire = has_overhead_wire
        self.vehicles = vehicles if vehicles is not None else []
        self.profit = profit
        self.fare = fare
        self.stations = stations if stations is not None else []
        self.traversal_time_hours = 0
        self.quality = self.base_quality
        self.maintenance_workers = 0
        # Places where ground-level track crossed a street when it was built: each has a yearly upkeep.
        self.ground_crossings = []
        # Upkeep of ground-level track, as a factor of street track's, by the people who lived there
        # when it was built: {(point, point): factor} (game_presets.ground_cost_factor).
        self.ground_upkeep = {}
        # Elevation levels: list of 'street', 'ground', 'above_ground', or 'underground' for each segment
        # Defaults to 'street' for all segments if not specified
        if elevation_levels is None:
            self.elevation_levels = ['street'] * max(1, len(route) - 1) if route else []
        else:
            self.elevation_levels = elevation_levels
        
        self.schedule = {
            'peak': 0.0,
            'off_peak': 0.0,
            'night': 0.0
        }
    
    def workers_at_stations(self) -> float:
        """Maintenance workers at all its stations: its own and, at hubs, those of the lines it shares them with."""
        return float(self.maintenance_workers or 0) + float(self.hub_workers or 0)

    def update_quality(self):
        """Update quality based on maintenance workers, locomotive quality, and railcar quality.
        Line quality = base (base_quality + maintenance_quality_gain(workers): diminishing returns, approaching +2.0)
        + locomotive quality contribution + railcar quality contribution.
        Locomotive quality contributes up to 0.3 to line quality (average of all locomotives on line).
        Railcar quality contributes up to 0.5 to line quality (average of all railcars on line).
        Quality range is now 1.0-15.0, with 10.0-15.0 reserved for first class cars.
        Max line quality is 3.0 (for ridership calculations), but individual vehicle quality can be up to 15.0."""
        # Maintenance workers on strike do no work (their line gets no quality from them).
        # Those of the company's other lines at shared stations look after this line too.
        working = self.workers_at_stations()
        owner = getattr(self, 'owner', None)
        try:
            rental = owner.get_worker_rental("Maintenance Worker") if owner is not None else None
            if rental is not None and rental.is_on_strike():
                working = 0
        except Exception:
            pass
        from game_presets import maintenance_quality_gain
        base_quality = min(3.0, self.base_quality + maintenance_quality_gain(working))
        
        locomotive_quality_sum = 0.0
        locomotive_count = 0
        for trainset in self.vehicles:
            if trainset and hasattr(trainset, 'locomotive') and trainset.locomotive:
                loco = trainset.locomotive
                if hasattr(loco, 'quality'):
                    if hasattr(loco, 'update_quality'):
                        loco.update_quality()
                    loco_quality = min(9.0, max(1.0, loco.quality))
                    locomotive_quality_sum += loco_quality
                    locomotive_count += 1
        
        locomotive_contribution = 0.0
        if locomotive_count > 0:
            avg_locomotive_quality = locomotive_quality_sum / locomotive_count
            locomotive_contribution = min(0.3, (avg_locomotive_quality - 1.0) / 8.0 * 0.3)
        
        railcar_quality_sum = 0.0
        railcar_count = 0
        for trainset in self.vehicles:
            if trainset and hasattr(trainset, 'cars') and trainset.cars:
                for car in trainset.cars:
                    if hasattr(car, 'quality'):
                        car_quality = min(15.0, max(1.0, car.quality))
                        railcar_quality_sum += car_quality
                        railcar_count += 1
        
        railcar_contribution = 0.0
        if railcar_count > 0:
            avg_railcar_quality = railcar_quality_sum / railcar_count
            railcar_contribution = min(0.5, (avg_railcar_quality - 1.0) / 14.0 * 0.5)
        
        self.quality = min(3.0, base_quality + locomotive_contribution + railcar_contribution)

    def get_owner(self):
        return self.owner
    
    def get_vehicles(self):
        return self.vehicles

    def add_station(self, station):
        """Add a station to this line"""
        if station not in self.stations:
            self.stations.append(station)
    
    def remove_station(self, station):
        """Remove a station from this line"""
        if station in self.stations:
            self.stations.remove(station)
    
    def get_stations(self):
        """Return list of stations on this line"""
        return self.stations
    
    def route_length_miles(self, route=None) -> float:
        """Real-world length of the route (grid length times the map's miles per cell)."""
        route = self.get_route() if route is None else route
        known = _ROUTE_LENGTHS.get(id(route))
        if known is not None and known[0] == route:     # (a copy: quick to compare, and still right after a change)
            grid_length = known[1]
        else:
            grid_length = 0.0
            for a, b in zip(route or [], (route or [])[1:]):
                grid_length += math.hypot(b[0] - a[0], b[1] - a[1])
            if route and all(type(p) is tuple for p in route):
                if len(_ROUTE_LENGTHS) > 2000:
                    _ROUTE_LENGTHS.clear()
                _ROUTE_LENGTHS[id(route)] = (list(route), grid_length)
        return grid_length * float(getattr(self, 'miles_per_grid_unit', 1.0) or 1.0)

    def calc_traversal_time(self, avg_speed_mph=30, include_station_dwell=True):
        """Calculate time (hours) to traverse the full line at average speed.
        Includes dwell time at each station when include_station_dwell is True."""
        try:
            route = self.get_route()
            if not route or len(route) < 2:
                return 0
            total_distance = self.route_length_miles(route)
            speed = self._effective_train_speed_mph(avg_speed_mph)
            if speed <= 0:
                return 0.0
            from game_presets import running_hours
            travel_hours = running_hours(total_distance, self.stops_on_the_way(), speed, self.running_pace())
            if include_station_dwell:
                num_stations = len(self.get_stations()) if hasattr(self, 'get_stations') else 0
                travel_hours += num_stations * self.running_pace()[2]
            self.traversal_time_hours = travel_hours
            return travel_hours
        except Exception:
            return 0

    def running_pace(self) -> tuple:
        """How its trains run between stations, what each stop costs them and how long they stand there (the average train's; none: a usual
        one's), slower the more of its track is at street level: game_presets.train_pace. Steady on bus and ferry
        lines."""
        from ai_specialties import _rail_vehicle_class
        from game_presets import train_pace
        paces, street = [], self.street_level_share()
        for vehicle in self.vehicles or []:
            loco = getattr(vehicle, 'locomotive', None) or vehicle
            paces.append(train_pace(getattr(loco, 'average_speed', None), getattr(loco, 'top_speed', None),
                                    _rail_vehicle_class(vehicle) == 'light', street,
                                    getattr(loco, 'stopping_time', None)))
        if not paces:
            return train_pace(street_share=street)
        return tuple(round(sum(p[k] for p in paces) / len(paces), 9 if k == 2 else 6) for k in (0, 1, 2))

    def street_level_share(self) -> float:
        """How much of its track (by length, 0-1) is at street level."""
        route, levels = self.route or [], getattr(self, 'elevation_levels', None) or []
        known = self.__dict__.get('_street_share_known')
        if known is not None and known[0] == levels and known[1] == route:
            return known[2]
        lengths = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(route, route[1:])]
        street = sum(d for i, d in enumerate(lengths) if i >= len(levels) or levels[i] == 'street')
        share = round(street / sum(lengths), 6) if sum(lengths) > 0 else 1.0
        self._street_share_known = (list(levels), list(route), share)
        return share

    def stops_on_the_way(self) -> int:
        """How many times a vehicle slows down for a station and starts again from one end to the other."""
        return max(0, len(self.get_stations() or []) - 1)

    def stop_speed_factor(self) -> float:
        """How many times its vehicles' average speed they really run at with the line's stops: more than 1
        with few stops, less with many or at street level (1 on bus and ferry lines)."""
        from game_presets import running_speed
        return running_speed(self.route_length_miles(), self.stops_on_the_way(), 1.0, self.running_pace())

    def _effective_train_speed_mph(self, fallback: float = 30.0) -> float:
        """Average speed from assigned trainsets (mph)."""
        speeds = []
        for vehicle in self.vehicles or []:
            loco = getattr(vehicle, 'locomotive', None)
            if loco is not None:
                for attr in ('average_speed', 'top_speed'):
                    s = getattr(loco, attr, None)
                    if isinstance(s, (int, float)) and not isinstance(s, bool):
                        speeds.append(float(s))
                        break
            else:
                s = getattr(vehicle, 'average_speed', None)
                if isinstance(s, (int, float)) and not isinstance(s, bool):
                    speeds.append(float(s))
        if not speeds:
            return float(fallback) if fallback else 30.0
        return sum(speeds) / len(speeds)
    
    def get_max_frequency_per_hour(self, time_period: str = 'peak') -> float:
        """Maximum physically feasible trains per hour (one direction).

        Limited by assigned trainsets, line length, train speed, station dwell and terminal
        turnaround. Trains pass each other, so the track itself sets no limit.
        """
        from game_presets import TERMINAL_TURNAROUND_MINUTES

        num_trains = len(self.vehicles) if self.vehicles else 0
        if num_trains <= 0:
            return 0.0

        speed = self._effective_train_speed_mph()
        one_way_hours = self.calc_traversal_time(avg_speed_mph=speed, include_station_dwell=True)
        if one_way_hours <= 0:
            return 0.0

        round_trip_hours = (2.0 * one_way_hours) + (TERMINAL_TURNAROUND_MINUTES / 60.0)
        from game_presets import round_schedule_frequency
        return round_schedule_frequency(num_trains / round_trip_hours)

    def round_trip_hours(self, trainset_avg_speed=30, current_year=1830, time_period='off_peak'):
        """Hours for one full round trip including turnaround."""
        if isinstance(self, Bus):
            trav_time = self.calc_traversal_time(
                avg_speed_mph=trainset_avg_speed, current_year=current_year, time_period=time_period,
            )
        else:
            trav_time = self.calc_traversal_time(avg_speed_mph=trainset_avg_speed)
        if trav_time <= 0:
            return 0.0
        from game_presets import TERMINAL_TURNAROUND_MINUTES
        return (2.0 * trav_time) + (TERMINAL_TURNAROUND_MINUTES / 60.0)

    def actual_frequency_per_hour(
        self, time_period: str, trainset_avg_speed=30, current_year=1830,
    ) -> float:
        """Scheduled trains/hour for one period after physical caps."""
        from game_presets import SCHEDULE_PERIODS
        if time_period not in SCHEDULE_PERIODS:
            return 0.0
        sched_freq = float(self.schedule.get(time_period, 0) or 0)
        if sched_freq <= 0:
            return 0.0
        round_trip = self.round_trip_hours(
            trainset_avg_speed=trainset_avg_speed,
            current_year=current_year,
            time_period=time_period,
        )
        if round_trip <= 0:
            return 0.0
        return min(sched_freq, self.get_max_frequency_per_hour(time_period))

    def scheduled_trips_per_year_by_period(
        self, trainset_avg_speed=30, hours_per_year=8760, current_year=1830,
    ) -> dict:
        """Annual one-way trip counts per timetable period (peak/off-peak/night)."""
        from game_presets import SCHEDULE_PERIOD_YEAR_FRACTIONS, SCHEDULE_PERIODS
        trips = {}
        # (off the roads a trip takes the same time all day: worked out once)
        all_day = not isinstance(self, Bus) and any(float(self.schedule.get(p, 0) or 0) > 0 for p in SCHEDULE_PERIODS)
        if all_day:
            most = self.get_max_frequency_per_hour() if self.round_trip_hours(
                trainset_avg_speed=trainset_avg_speed, current_year=current_year) > 0 else 0.0
        for period in SCHEDULE_PERIODS:
            if all_day:
                freq = max(0.0, min(float(self.schedule.get(period, 0) or 0), most))
            else:
                freq = self.actual_frequency_per_hour(
                    period, trainset_avg_speed=trainset_avg_speed, current_year=current_year,
                )
            frac = SCHEDULE_PERIOD_YEAR_FRACTIONS[period]
            trips[period] = int(freq * frac * hours_per_year)
        return trips
    
    def set_schedule_frequency(self, time_period: str, frequency: float):
        """Set schedule frequency for a time period.
        Frequency is capped at the physical limit from the assigned trainsets.
        Clearing profit cache ensures next profit calculation uses the new schedule."""
        from game_presets import normalize_schedule_frequency
        max_frequency = self.get_max_frequency_per_hour(time_period)
        self.schedule[time_period] = normalize_schedule_frequency(frequency, max_frequency)
        if hasattr(self, '_cached_profit'):
            delattr(self, '_cached_profit')
        if hasattr(self, '_cached_profit_year'):
            delattr(self, '_cached_profit_year')
    
    def service_frequency_per_year(self, trainset_avg_speed=30, hours_per_year=8760, current_year=1830, time_period='off_peak'):
        """Total scheduled one-way trips per year across all timetable periods."""
        del time_period  # kept for API compatibility; trips are summed per period
        by_period = self.scheduled_trips_per_year_by_period(
            trainset_avg_speed=trainset_avg_speed,
            hours_per_year=hours_per_year,
            current_year=current_year,
        )
        return int(sum(by_period.values()))

    def _cost_round_trip_hours(self, time_period: str) -> float:
        """Round trip (both ways, station dwell, terminal turnaround) as the line's maximum
        frequency counts it."""
        from game_presets import TERMINAL_TURNAROUND_MINUTES
        one_way = self.calc_traversal_time(avg_speed_mph=self._effective_train_speed_mph(),
                                           include_station_dwell=True)
        return (2.0 * one_way + TERMINAL_TURNAROUND_MINUTES / 60.0) if one_way and one_way > 0 else 0.0

    def busy_vehicles(self, time_period: str, frequency: float = None) -> float:
        """Vehicles the timetable keeps running in ``time_period``: trains/hour x round-trip
        hours (at most the vehicles assigned). ``frequency``: a planned trains/hour instead of
        the line's own."""
        n = len(self.vehicles or [])
        if n <= 0:
            return 0.0
        freq = float(self.schedule.get(time_period, 0) or 0) if frequency is None else float(frequency or 0)
        freq = min(freq, float(self.get_max_frequency_per_hour(time_period) or 0))
        if freq <= 0:
            return 0.0
        return min(float(n), freq * self._cost_round_trip_hours(time_period))

    def vehicle_hours_per_year(self, schedule: dict = None) -> float:
        """Train-hours a year: each period's busy vehicles x that period's hours of the year.
        ``schedule``: a planned timetable instead of the line's own."""
        from game_presets import SCHEDULE_PERIOD_YEAR_FRACTIONS, SCHEDULE_PERIODS, HOURS_PER_YEAR
        sched = schedule if schedule is not None else (self.schedule or {})
        return sum(self.busy_vehicles(p, float(sched.get(p, 0) or 0))
                   * SCHEDULE_PERIOD_YEAR_FRACTIONS[p] * HOURS_PER_YEAR for p in SCHEDULE_PERIODS)

    def vehicle_hours_each(self, schedule: dict = None) -> float:
        """Train-hours a year of each assigned vehicle (they share the running equally)."""
        n = len(self.vehicles or [])
        return self.vehicle_hours_per_year(schedule) / n if n else 0.0

    def calc_schedule_operating_cost(self, current_year: int = None, schedule: dict = None) -> int:
        """Train operating cost a year: every vehicle's price per train-hour (its fuel,
        game_presets.RESOURCE_*, plus the flat crew and upkeep rates, TRAIN_HOUR_FLAT_RATES) x
        its train-hours. Charged at the year end with the resource costs."""
        if not self.vehicles:
            return 0
        from game_presets import resource_prices_per_train_hour, train_hour_flat_rate
        year = int(current_year) if current_year is not None else 1830
        prices = resource_prices_per_train_hour(year)
        flat = train_hour_flat_rate(year)
        hours = self.vehicle_hours_each(schedule)
        if hours <= 0:
            return 0
        return int(round(sum(vehicle_train_hour_price(v, prices, flat) for v in self.vehicles) * hours))

    def calc_profit(self, current_year=1830):
        """Calculate profit based on the number of times each trainset passes each station each year.
        Each pass of a station by a trainset generates revenue = fare * capacity * capacity_util.
        A trainset passes each station twice per round trip (once forward, once backward).
        Profit is limited by the population at each station location.
        If engineers are on strike, no profit is generated (trains cannot run)."""
        total_profit = 0
        
        if len(self.stations) == 0:
            # No stations, no profit
            self.profit = 0
            return 0
        
        # Check if engineers are on strike - if so, no trains can run, so no profit
        try:
            if hasattr(self, 'owner') and self.owner:
                from worker import ENGINEER
                engineer_rental = self.owner.get_worker_rental(ENGINEER.name)
                if engineer_rental and engineer_rental.is_on_strike():
                    # Engineers on strike - no trains can run, no profit
                    self.profit = 0
                    return 0
        except (AttributeError, ImportError):
            pass
        
        # Get current year for inflation calculation
        if current_year is None:
            current_year = 1830  # Default
            try:
                if hasattr(self, 'owner') and self.owner:
                    game = self.owner.__dict__.get('_game', None)
                    if game:
                        current_year = game.get_year()
                elif hasattr(self, '_game'):
                    current_year = self._game.get_year()
            except:
                pass
        
        # Get event effects (e.g., automobile competition reducing profits)
        event_profit_multiplier = 1.0
        try:
            if hasattr(self, 'owner') and self.owner:
                game = self.owner.__dict__.get('_game', None)
                if game and hasattr(game, 'event_system'):
                    event_effects = game.event_system.get_combined_effects(current_year)
                    event_profit_multiplier = event_effects.get('profit_multiplier', 1.0)
            elif hasattr(self, '_game'):
                if hasattr(self._game, 'event_system'):
                    event_effects = self._game.event_system.get_combined_effects(current_year)
                    event_profit_multiplier = event_effects.get('profit_multiplier', 1.0)
        except:
            pass
        
        # Calculate max acceptable fare (the base fare of the year).
        from inflation_utils import get_nominal_fare_cap
        _, max_acceptable_fare = get_nominal_fare_cap(int(current_year))
        
        # If fare is too high, reduce capacity utilization (people won't ride)
        effective_fare = min(self.fare, max_acceptable_fare)
        base_capacity_util = 0.6
        if self.fare > max_acceptable_fare:
            # Reduce utilization if fare is too high
            fare_penalty = (self.fare - max_acceptable_fare) / max_acceptable_fare
            base_capacity_util = max(0.1, base_capacity_util * (1 - fare_penalty * 0.8))  # Up to 80% reduction

        # Line quality (maintenance workers + rolling stock) increases ridership (RULES.md; max quality 3.0)
        if hasattr(self, 'update_quality'):
            try:
                self.update_quality()
            except (AttributeError, TypeError, ValueError):
                pass
        q = float(getattr(self, 'quality', 1.0) or 1.0)
        q = max(1.0, min(3.0, q))
        quality_ridership_mult = 1.0 + (q - 1.0) * 0.25  # 1.0 at quality 1, 1.5 at quality 3
        base_capacity_util = min(0.95, base_capacity_util * quality_ridership_mult)
        
        # Get map to access population data
        game_map = None
        try:
            if hasattr(self, 'owner') and self.owner:
                game = self.owner.__dict__.get('_game', None)
                if game:
                    game_map = game.get_map()
            elif hasattr(self, '_game'):
                game_map = self._game.get_map()
        except:
            pass
        
        # Check if line has vehicles
        if not self.vehicles or len(self.vehicles) == 0:
            self.profit = 0
            return 0
        
        for vehicle in self.vehicles:
            if not vehicle or not hasattr(vehicle, 'locomotive') or not vehicle.locomotive:
                continue
            # Calculate how many round trips this trainset makes per year
            try:
                service_freq = self.service_frequency_per_year(trainset_avg_speed=vehicle.locomotive.average_speed)
            except (AttributeError, TypeError) as e:
                continue
            if service_freq == 0:
                continue
            passes_per_station_per_year = service_freq * 2
            PROFIT_MULTIPLIER = 0.02  
            
            for station in self.stations:
                station_x = station.get_x()
                station_y = station.get_y()
                max_passengers_per_year = 0
                if game_map and hasattr(game_map, 'get_available_passengers'):
                    # Approximate passenger availability by time-of-day:
                    # use a weighted average of peak/off-peak/night participation.
                    peak = game_map.get_available_passengers(station_x, station_y, "peak")
                    off_peak = game_map.get_available_passengers(station_x, station_y, "off_peak")
                    night = game_map.get_available_passengers(station_x, station_y, "night")
                    max_passengers_per_year = int(peak * 0.4 + off_peak * 0.4 + night * 0.2)
                vehicle_capacity = vehicle.get_capacity()
                potential_passengers_per_pass = vehicle_capacity * base_capacity_util
                total_potential_passengers = passes_per_station_per_year * potential_passengers_per_pass
                if max_passengers_per_year == 0:
                    actual_capacity_util = base_capacity_util
                else:
                    actual_passengers_per_year = min(total_potential_passengers, max_passengers_per_year)
                    # Calculate actual capacity utilization based on population limit
                    # Ensure minimum utilization of 10% even if population is very low
                    if total_potential_passengers > 0:
                        pop_utilization = actual_passengers_per_year / total_potential_passengers
                        # Use at least 10% of base capacity, even if population is limiting
                        actual_capacity_util = max(0.1, pop_utilization) * base_capacity_util
                    else:
                        actual_capacity_util = base_capacity_util * 0.1  # Minimum 10% of base
                
                # Revenue uses the line fare as set (not inflation-adjusted).
                profit_per_pass = effective_fare * vehicle_capacity * actual_capacity_util * PROFIT_MULTIPLIER
                # Total profit from this trainset passing this station
                station_profit = passes_per_station_per_year * profit_per_pass
                total_profit += station_profit
        
        # Apply event effects (e.g., automobile competition)
        total_profit = total_profit * event_profit_multiplier
        
        self.profit = int(total_profit)
        return self.profit
    
    def unbuilt_segments(self) -> set:
        """The segments of its route still being built: gaps before a piece that was finished first
        (operations._open_route_piece). They cost nothing and nothing runs there."""
        edges = getattr(self, '_unbuilt_edges', None)
        if not edges:
            return set()
        from operations import _normalize_route_edge
        return {i for i, (a, b) in enumerate(zip(self.route, self.route[1:])) if _normalize_route_edge(a, b) in edges}

    def track_upkeep_factor(self, segment: int) -> float:
        """Upkeep of the route's segment as a factor of TRACK_UPKEEP_PER_UNIT: before that of its level, not 1 only for ground-level
        track, by the population when it was built (ground_upkeep), bridges and tunnels over open water, and track several lines run on
        (line_duplicates): each pays its part, and none where it pays another company rent. Times the factor of its
        level (level_upkeep_factor)."""
        shares = getattr(self, '_track_shares', None)
        part = shares[segment] if shares and len(shares) == len(self.route) - 1 else 1.0
        return part * self.ground_upkeep_factor(segment) * self.level_upkeep_factor(segment)

    upkeep_by_level = True      # (game_presets.LEVEL_UPKEEP_FACTOR)

    def level_upkeep_factor(self, segment: int = None) -> float:
        """How many times the usual maintenance the segment's level makes it cost (game_presets.LEVEL_UPKEEP_FACTOR);
        without a segment, the average of the line's track by length. 1 for bus and ferry lines."""
        if not self.upkeep_by_level:
            return 1.0
        from game_presets import LEVEL_UPKEEP_FACTOR
        levels, route = getattr(self, 'elevation_levels', None) or [], self.route or []
        factor = lambda i: LEVEL_UPKEEP_FACTOR.get(levels[i] if i < len(levels) else 'street', 1.0)
        if segment is not None:
            return factor(segment)
        gaps = self.unbuilt_segments()
        lengths = [0.0 if i in gaps else math.hypot(b[0] - a[0], b[1] - a[1]) for i, (a, b) in enumerate(zip(route, route[1:]))]
        total = sum(lengths)
        return sum(d * factor(i) for i, d in enumerate(lengths)) / total if total > 0 else LEVEL_UPKEEP_FACTOR['street']

    def ground_upkeep_factor(self, segment: int) -> float:
        known = getattr(self, 'ground_upkeep', None)
        levels = getattr(self, 'elevation_levels', None) or []
        if not known or segment >= len(levels) or levels[segment] == 'street':
            return 1.0
        from operations import _normalize_route_edge
        return float(known.get(_normalize_route_edge(self.route[segment], self.route[segment + 1]), 1.0))

    def calc_maitnance(self, current_year: int = None):
        """Calculate maintenance costs: vehicles and track length.
        Track cost is per unit of route distance (ground-level track: track_upkeep_factor), not per
        polyline vertex, so OSM street
        polylines are not penalized for having more points than a straight chord.
        Running the trains (fuel per train-hour) is charged separately: calc_schedule_operating_cost."""
        import math
        total_maitnance = 0
        for vehicle in self.vehicles:
            total_maitnance += vehicle.get_maitnance_costs(current_year)
        total_maitnance *= self.level_upkeep_factor()
        # Distance-based track maintenance (grid units ≈ km). Vertex count must not matter.
        from game_presets import TRACK_UPKEEP_PER_UNIT
        total_distance = 0.0
        route = self.route or []
        gaps = self.unbuilt_segments()
        for i in range(len(route) - 1):
            if i in gaps:
                continue
            x1, y1 = float(route[i][0]), float(route[i][1])
            x2, y2 = float(route[i + 1][0]), float(route[i + 1][1])
            total_distance += math.hypot(x2 - x1, y2 - y1) * self.track_upkeep_factor(i)
        total_maitnance += int(round(total_distance * TRACK_UPKEEP_PER_UNIT))

        self.maitnance = total_maitnance
        return self.maitnance
    
    def get_price(self, current_year=None):
        # Get current year for inflation
        if current_year is None:
            current_year = 1830  # Default
            try:
                if hasattr(self, 'owner') and self.owner:
                    game = self.owner.__dict__.get('_game', None)
                    if game:
                        current_year = game.get_year()
                elif hasattr(self, '_game'):
                    current_year = self._game.get_year()
            except:
                pass
        
        # Inflation: use shared inflation so game setting applies
        from inflation_utils import get_inflation_factor
        inflation_factor = get_inflation_factor(current_year, max_factor=5.5)
        
        # Calculate actual distance of the line (not just number of points)
        import math
        total_distance = 0.0
        gaps = self.unbuilt_segments()
        if len(self.route) > 1:
            for i in range(len(self.route) - 1):
                if i in gaps:
                    continue
                x1, y1 = self.route[i]
                x2, y2 = self.route[i + 1]
                total_distance += math.hypot(x2 - x1, y2 - y1)
        
        # Base price per unit distance
        BASE_PRICE_PER_UNIT = 150
        base_price = BASE_PRICE_PER_UNIT * total_distance
        
        profit = self.calc_profit(current_year=current_year)
        return int((base_price + profit * 10) * inflation_factor) 
    
    def __bool__(self):
        return len(self.route) > 0



class Ferry(Line):
    """Ferry line - can traverse water and areas within 60m of water.
    Only terminals need to be constructed, the route itself is free."""
    base_quality = FERRY_LINE_BASE_QUALITY
    upkeep_by_level = False

    def running_pace(self) -> tuple:
        from game_presets import FERRY_PACE, steady_pace
        return steady_pace(self.vehicles, FERRY_PACE)

    def __init__(self,
                 name: str,
                 object_id: int,
                 route: list,
                 owner: Player,
                 vehicles: list = None,
                 fare: int = 10,
                 profit: int = 0,
                 stations: list = None):
        vehicles = vehicles if vehicles is not None else []
        super().__init__(name, object_id, route, owner, vehicles, fare=fare, profit=profit, stations=stations)
        self.owner = owner
        self.vehicles = vehicles
        self.profit = profit
        self.fare = fare
        self.stations = stations if stations is not None else []
        self.traversal_time_hours = 0
        self.quality = self.base_quality
        self.maintenance_workers = 0
        
        # Schedule: frequencies per hour for different time periods
        self.schedule = {
            'peak': 0.0,
            'off_peak': 0.0,
            'night': 0.0
        }
    
    def can_traverse_water(self) -> bool:
        """Ferries can traverse water."""
        return True
    
    def can_traverse_land(self) -> bool:
        """Ferries cannot traverse land."""
        return False


class Bus(Line):
    """Bus line - can only traverse streets/roads, not water or off-road terrain.
    Buses are cheaper to build but get stuck in traffic when it exists."""
    base_quality = BUS_LINE_BASE_QUALITY
    upkeep_by_level = False

    def running_pace(self) -> tuple:
        from game_presets import steady_pace
        return steady_pace(self.vehicles)

    def __init__(self,
                 name: str,
                 object_id: int,
                 route: list,
                 owner: Player,
                 vehicles: list = None,
                 fare: int = 10,
                 profit: int = 0,
                 stations: list = None):
        vehicles = vehicles if vehicles is not None else []
        super().__init__(name, object_id, route, owner, vehicles, fare=fare, profit=profit, stations=stations)
        self.owner = owner
        self.vehicles = vehicles if vehicles is not None else []
        self.profit = profit
        self.fare = fare
        self.stations = stations if stations is not None else []
        self.traversal_time_hours = 0
        self.quality = self.base_quality
        self.maintenance_workers = 0
        
        self.schedule = {
            'peak': 0.0,
            'off_peak': 0.0,
            'night': 0.0
        }
        self.num_busways = 0
        self.street_traffic = None
    
    def can_traverse_water(self) -> bool:
        """Buses cannot traverse water."""
        return False
    
    def can_traverse_land(self) -> bool:
        """Buses can traverse land, but only on streets/roads."""
        return True
    
    def calc_traversal_time(self, avg_speed_mph=20, current_year=1830, time_period='off_peak', include_station_dwell=True):
        """Calculate time (hours) to traverse the full bus line at average speed."""
        try:
            route = self.get_route()
            if not route or len(route) < 2:
                return 0
            total_distance = self.route_length_miles(route)

            speed = self._effective_bus_speed_mph(avg_speed_mph)
            effective_speed = speed / self.traffic(time_period)

            travel_hours = total_distance / effective_speed if effective_speed > 0 else 0
            if include_station_dwell:
                num_stations = len(self.get_stations()) if hasattr(self, 'get_stations') else 0
                travel_hours += num_stations * self.running_pace()[2]
            self.traversal_time_hours = travel_hours
            return travel_hours
        except Exception:
            return 0

    def _effective_bus_speed_mph(self, fallback: float = 20.0) -> float:
        speeds = []
        for vehicle in self.vehicles or []:
            s = getattr(vehicle, 'average_speed', None) or getattr(vehicle, 'top_speed', None)
            if s is not None:
                speeds.append(float(s))
        if not speeds:
            return float(fallback) if fallback else 20.0
        return sum(speeds) / len(speeds)
    
    def traffic(self, time_period: str) -> float:
        """How many times longer than on empty streets the line's buses take in ``time_period``
        ('peak', 'off_peak' or 'night'): the car traffic along it (street_traffic, kept up to date by
        Operations.refresh_bus_traffic), or 1 on a separated busway."""
        if self.num_busways > 0:
            return 1.0
        return max(1.0, float((self.__dict__.get('street_traffic') or {}).get(time_period, 1.0)))

    def _cost_round_trip_hours(self, time_period: str) -> float:
        """Round trip as the bus line's maximum frequency counts it (traffic by period)."""
        from game_presets import TERMINAL_TURNAROUND_MINUTES
        trav = self.calc_traversal_time(current_year=1830, time_period=time_period, include_station_dwell=True)
        return (2.0 * trav + TERMINAL_TURNAROUND_MINUTES / 60.0) if trav and trav > 0 else 0.0

    def get_max_frequency_per_hour(self, time_period: str = 'peak') -> float:
        """Maximum physically feasible buses per hour."""
        from game_presets import (
            BUS_STREET_CAPACITY_PER_HOUR, TERMINAL_TURNAROUND_MINUTES, TRACK_CAPACITY_TRAINS_PER_HOUR_BASE)

        num_buses = len(self.vehicles) if self.vehicles else 0
        if num_buses <= 0:
            return 0.0

        trav_time = self.calc_traversal_time(current_year=1830, time_period=time_period, include_station_dwell=True)
        if trav_time <= 0:
            return 0.0

        round_trip_hours = (2.0 * trav_time) + (TERMINAL_TURNAROUND_MINUTES / 60.0)
        max_by_buses = num_buses / round_trip_hours

        if self.num_busways > 0:
            busway_capacity = self.num_busways * TRACK_CAPACITY_TRAINS_PER_HOUR_BASE
        else:
            busway_capacity = BUS_STREET_CAPACITY_PER_HOUR
        from game_presets import round_schedule_frequency
        return round_schedule_frequency(min(busway_capacity, max_by_buses))
    
    def set_schedule_frequency(self, time_period: str, frequency: float):
        """Set schedule frequency for a time period.
        Frequency is capped at physical feasible limit.
        Clearing profit cache ensures next profit calculation uses the new schedule."""
        from game_presets import normalize_schedule_frequency
        max_frequency = self.get_max_frequency_per_hour(time_period)
        self.schedule[time_period] = normalize_schedule_frequency(frequency, max_frequency)
        if hasattr(self, '_cached_profit'):
            delattr(self, '_cached_profit')
        if hasattr(self, '_cached_profit_year'):
            delattr(self, '_cached_profit_year')
    
class Road(RightOfWay):
    def __init__(self,
                 name,
                 object_id,
                 route,
                 year_built: int = None):
        super().__init__(name,
                         object_id,
                         route)
        self.year_built = year_built 
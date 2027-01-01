from line import Line
# Dynamic map preset loading - allows custom maps without modifying main code
from map_preset_loader import load_map_preset, get_replacement_preset, is_map_preset, get_map_bounds, get_map_timeline, list_available_presets, preset_has_water_areas, preset_has_population_init, get_default_map_bounds, get_default_map_timeline, get_default_map_zoom, get_default_population_settings, default_grid_population_at, get_preset_water_mask, DEFAULT_PRESET_NAME
from map_presets import OSM_SETTINGS  # settings shared by every map



# People settle near stations, but across the neighbourhood a station serves, not in its one
# cell: the pull falls off with distance as exp(-(d / STATION_AREA_SCALE_MILES)^2), out to
# STATION_AREA_REACH_SCALES of those scales.
STATION_AREA_SCALE_MILES = 0.75
STATION_AREA_REACH_SCALES = 2.5
# (This is for the towns that spring up around stations. How much faster places grow for their stations and
# streets depends on where people can get to from them: growth_bonus, travel_access.)
# Neighbourhoods grow at different rates: the yearly random growth of each cell comes from a
# field drawn on blocks of this many cells and blended between them (no lone cell races ahead).
GROWTH_FIELD_BLOCK = 4
# The random swing: each block's lean (how much faster or slower than the map it grows) drifts
# from year to year instead of being drawn afresh, so an area that is booming keeps booming for
# a while. Each year the lean keeps GROWTH_SWING_PERSISTENCE of itself plus a random nudge; its
# typical size is GROWTH_SWING_SPREAD (within the preset's location_growth_variation limits).
GROWTH_SWING_PERSISTENCE = 0.9
GROWTH_SWING_SPREAD = 0.02


def station_area_weights(points, population: dict, miles_per_grid_unit: float,
                         scale_miles: float = None, sums: dict = None) -> dict:
    """{cell: pull} for populated cells near any of ``points`` (grid x, y): the strongest of
    exp(-(d / scale)^2) over the points, d and scale in grid units (see STATION_AREA_*;
    ``scale_miles`` instead of STATION_AREA_SCALE_MILES when given). ``sums``: filled with the pulls
    of all the points added up."""
    import math
    scale_miles = STATION_AREA_SCALE_MILES if scale_miles is None else float(scale_miles)
    scale = scale_miles / max(1e-9, float(miles_per_grid_unit or 1.0))
    reach = STATION_AREA_REACH_SCALES * scale
    r = int(math.ceil(reach))
    weights: dict = {}
    for px, py in points:
        cx, cy = int(round(px)), int(round(py))
        for x in range(cx - r, cx + r + 1):
            for y in range(cy - r, cy + r + 1):
                d = math.hypot(x - px, y - py)
                if d > reach or population.get((x, y), 0) <= 0:
                    continue
                w = math.exp(-(d / scale) ** 2)
                if sums is not None:
                    sums[(x, y)] = sums.get((x, y), 0.0) + w
                if w > weights.get((x, y), 0.0):
                    weights[(x, y)] = w
    return weights


def smooth_growth_field(rng, low: float, high: float, block: int = GROWTH_FIELD_BLOCK):
    """A function (x, y) -> random growth factor in [low, high] that varies smoothly across the
    map: values drawn at the corners of block x block squares and blended bilinearly between."""
    corners: dict = {}

    def corner(i, j):
        v = corners.get((i, j))
        if v is None:
            v = corners[(i, j)] = rng.uniform(low, high)
        return v

    def field(x, y):
        fx, fy = x / block, y / block
        i, j = int(fx // 1), int(fy // 1)
        tx, ty = fx - i, fy - j
        return ((corner(i, j) * (1 - tx) + corner(i + 1, j) * tx) * (1 - ty)
                + (corner(i, j + 1) * (1 - tx) + corner(i + 1, j + 1) * tx) * ty)
    return field


def drifting_growth_field(swing: dict, rng, low: float, high: float, block: int = GROWTH_FIELD_BLOCK,
                          persistence: float = GROWTH_SWING_PERSISTENCE,
                          spread: float = GROWTH_SWING_SPREAD):
    """This year's growth field (x, y) -> factor, from the blocks' leans in ``swing``
    {(i, j): lean}. Each lean is moved once: lean * persistence + a random nudge (a new block
    starts from a random lean), kept so 1 + lean stays within [low, high]. Blended between
    block corners as in smooth_growth_field."""
    import math
    nudge = spread * math.sqrt(max(0.0, 1.0 - persistence * persistence))
    lo, hi = float(low) - 1.0, float(high) - 1.0
    moved: dict = {}

    def corner(i, j):
        v = moved.get((i, j))
        if v is None:
            old = swing.get((i, j))
            v = rng.gauss(0.0, spread) if old is None else old * persistence + rng.gauss(0.0, nudge)
            v = moved[(i, j)] = swing[(i, j)] = min(hi, max(lo, v))
        return 1.0 + v

    def field(x, y):
        fx, fy = x / block, y / block
        i, j = int(fx // 1), int(fy // 1)
        tx, ty = fx - i, fy - j
        return ((corner(i, j) * (1 - tx) + corner(i + 1, j) * tx) * (1 - ty)
                + (corner(i, j + 1) * (1 - tx) + corner(i + 1, j + 1) * tx) * ty)
    return field


def population_target_for_year(targets: dict, year: int) -> float:
    """The map's total population in ``year`` from its milestone targets {year: population}.

    Between two milestones the population changes by the same proportion every year (steady
    percentage growth), not by the same number of people: a straight line would grow fast right
    after a milestone and slowly before the next.
    """
    years = sorted(targets.keys())
    if year <= years[0]:
        return float(targets[years[0]])
    if year >= years[-1]:
        return float(targets[years[-1]])
    y_lo = years[0]
    for y_hi in years[1:]:
        if year <= y_hi:
            lo, hi = float(targets[y_lo]), float(targets[y_hi])
            t = (year - y_lo) / (y_hi - y_lo)
            if lo <= 0 or hi <= 0:
                return lo * (1 - t) + hi * t
            return lo * (hi / lo) ** t
        y_lo = y_hi
    return float(targets[years[-1]])


class Map:
    def __init__(self,
                 grid: dict = dict(),
                 lines_list: list = [],
                 roads: dict = dict(),
                 width: int = 1,
                 height: int = 1,
                 use_osm: bool = True,
                 map_center_lat: float = None,
                 map_center_lon: float = None,
                 map_preset_name: str = None):
        """The map contains many things:
        Grid squares are represented by a dictionary: the point is the key, the data is in grid_point.
        The lines are a dictionary (line_name:Line)
        
        If use_osm is True, the map uses OpenStreetMap data for rights of way.
        map_center_lat and map_center_lon define the center point for OSM queries.
        map_preset_name: Optional explicit preset name - skips auto-detection."""
        self.grid = grid
        self.lines = dict()
        for l in lines_list:
            self.lines[l.name] = l
        self.roads = roads
        self.width = width
        self.height = height
        self.use_osm = use_osm
        if not hasattr(self, 'stations'):
            self.stations = []
        
        # Map type: use explicit preset if provided, else auto-detect
        self.map_preset_name = None
        self.has_preset_water = False
        self.has_preset_population = False
        
        if map_preset_name and map_preset_name in list_available_presets():
            self.map_preset_name = map_preset_name
            self.has_preset_water = preset_has_water_areas(map_preset_name)
            self.has_preset_population = preset_has_population_init(map_preset_name)
        else:
            try:
                for preset_name in list_available_presets():
                    if is_map_preset(preset_name, map_center_lat, map_center_lon, width, height):
                        found, preset_name = preset_name, get_replacement_preset(preset_name)
                        self.map_preset_name = preset_name
                        if preset_name != found:   # (the map that takes its place may be larger)
                            size = get_map_bounds(preset_name) or {}
                            self.width, self.height = size.get('width', width), size.get('height', height)
                        self.has_preset_water = preset_has_water_areas(preset_name)
                        self.has_preset_population = preset_has_population_init(preset_name)
                        break
            except Exception:
                pass
        
        # Set center coordinates based on map type (using dynamic preset loader)
        if self.map_preset_name:
            # Try to get bounds and timeline from preset
            preset_bounds = get_map_bounds(self.map_preset_name)
            preset_timeline = get_map_timeline(self.map_preset_name)
            
            if preset_bounds:
                self.map_center_lat = preset_bounds.get('center_lat', map_center_lat if map_center_lat is not None else 0.0)
                self.map_center_lon = preset_bounds.get('center_lon', map_center_lon if map_center_lon is not None else 0.0)
            else:
                self.map_center_lat = map_center_lat if map_center_lat is not None else 0.0
                self.map_center_lon = map_center_lon if map_center_lon is not None else 0.0
            
            if preset_timeline:
                self.start_year = preset_timeline.get('start_year', 1830)
                self.end_year = preset_timeline.get('end_year', 2050)
            else:
                self.start_year = 1830
                self.end_year = 2050
            
            # Try to get zoom settings
            preset = load_map_preset(self.map_preset_name)
            if preset and hasattr(preset, f"get_{self.map_preset_name}_zoom"):
                try:
                    self.zoom_settings = getattr(preset, f"get_{self.map_preset_name}_zoom")()
                except:
                    self.zoom_settings = get_default_map_zoom()
            elif preset and hasattr(preset, "MAP_ZOOM"):
                self.zoom_settings = preset.MAP_ZOOM
            else:
                self.zoom_settings = get_default_map_zoom()
        else:
            # Standard/default map
            self.map_center_lat = map_center_lat if map_center_lat is not None else get_default_map_bounds()['center_lat']
            self.map_center_lon = map_center_lon if map_center_lon is not None else get_default_map_bounds()['center_lon']
            self.start_year = get_default_map_timeline()['start_year']
            self.end_year = get_default_map_timeline()['end_year']
            self.zoom_settings = get_default_map_zoom()
        
        self.osm_integration = None
        if use_osm:
            try:
                from osm_integration import OSMIntegration
                init_timeout = min(OSM_SETTINGS['timeout'], 2.0)
                self.osm_integration = OSMIntegration(timeout=init_timeout)
            except ImportError:
                self.use_osm = False
                import warnings
                warnings.warn("OSM integration disabled: requests module is required for OSM integration. Install with: pip install requests")
            except Exception as e:
                self.use_osm = False
                import warnings
                warnings.warn(f"OSM integration disabled due to error: {e}")
        
        # Initialize OSM tile system for land/water detection
        # This is stored per map instance and used for all water/land calculations
        self.tile_system = None
        if use_osm and self.osm_integration:
            try:
                from osm_tile_system import OSMTileSystem
                self.tile_system = OSMTileSystem(
                    map_width=width,
                    map_height=height,
                    map_center_lat=self.map_center_lat,
                    map_center_lon=self.map_center_lon,
                    tile_size=0.0005,  # ~55m per tile (dramatically increased resolution)
                    osm_integration=self.osm_integration
                )
                # Tell the tile system whether this map has its own water test
                if hasattr(self, 'has_preset_water'):
                    self.tile_system.has_preset_water = self.has_preset_water
                # Each preset's own water test (the tile system must not assume another map's).
                _preset_mod = load_map_preset(self.map_preset_name) if self.map_preset_name else None
                if _preset_mod is not None and hasattr(_preset_mod, 'is_water_location'):
                    self.tile_system.preset_water_fn = _preset_mod.is_water_location
                _mask = get_preset_water_mask(self.map_preset_name)
                self.tile_system.preset_water_authoritative = bool(_mask is not None and _mask.has_data())

                # CRITICAL FIX: Ensure tile system bounds match preset map bounds.
                # Without this, grid->latlon conversion can be inconsistent with UI rendering,
                # causing false "too far from water" rejections for ferry lines.
                try:
                    bounds = get_map_bounds(self.map_preset_name) if self.map_preset_name else None
                    if bounds and all(k in bounds for k in ("min_lat", "min_lon", "max_lat", "max_lon")):
                        self.tile_system.set_bounds(bounds["min_lat"], bounds["min_lon"], bounds["max_lat"], bounds["max_lon"])
                except Exception:
                    # If bounds override fails, continue with center-based bounds.
                    pass
            except Exception as e:
                import warnings
                warnings.warn(f"OSM tile system initialization failed: {e}")
        
        # Store reference to game (set after Map creation)
        self._game = None
        
        # Population system: each location (x, y) has a limited number of people
        # Population is stored as {(x, y): population_count}
        # Delegate to preset-specific initialization functions
        # Try custom preset first, then fall back to hardcoded presets
        if self.map_preset_name and self.map_preset_name != DEFAULT_PRESET_NAME and preset_has_population_init(self.map_preset_name):
            # Custom preset - try to initialize population
            preset = load_map_preset(self.map_preset_name)
            if preset:
                try:
                    # Try to find population initialization function
                    if hasattr(preset, f"initialize_{self.map_preset_name}_population"):
                        init_func = getattr(preset, f"initialize_{self.map_preset_name}_population")
                        self.population = init_func(self.width, self.height, self.map_center_lat, self.map_center_lon)
                    elif hasattr(preset, "get_population_at_location"):
                        # Initialize population grid using get_population_at_location
                        self.population = {}
                        bounds = get_map_bounds(self.map_preset_name) or {}
                        min_lat = bounds.get('min_lat', self.map_center_lat - 0.5)
                        max_lat = bounds.get('max_lat', self.map_center_lat + 0.5)
                        min_lon = bounds.get('min_lon', self.map_center_lon - 0.5)
                        max_lon = bounds.get('max_lon', self.map_center_lon + 0.5)
                        
                        for x in range(self.width + 1):
                            for y in range(self.height + 1):
                                lat = min_lat + (y / self.height) * (max_lat - min_lat) if self.height > 0 else self.map_center_lat
                                lon = min_lon + (x / self.width) * (max_lon - min_lon) if self.width > 0 else self.map_center_lon
                                is_water = False
                                if hasattr(preset, "is_water_location"):
                                    try:
                                        is_water = preset.is_water_location(lat, lon, self.osm_integration)
                                    except:
                                        is_water = preset.is_water_location(lat, lon) if hasattr(preset.is_water_location, '__code__') and preset.is_water_location.__code__.co_argcount == 2 else False
                                pop = preset.get_population_at_location(lat, lon, is_water, x, y, self.width, self.height)
                                self.population[(x, y)] = pop
                    else:
                        # Fallback: use standard population
                        self.population = {}
                        for x in range(self.width + 1):
                            for y in range(self.height + 1):
                                self.population[(x, y)] = default_grid_population_at(x, y, self.width, self.height)
                except Exception as e:
                    import warnings
                    warnings.warn(f"Failed to initialize population for custom preset {self.map_preset_name}: {e}")
                    # Fallback to standard
                    self.population = {}
                    for x in range(self.width + 1):
                        for y in range(self.height + 1):
                            self.population[(x, y)] = default_grid_population_at(x, y, self.width, self.height)
            else:
                # Preset module failed to load (load_map_preset returned None) - fall back to standard
                import warnings
                warnings.warn(f"Preset {self.map_preset_name} could not be loaded; using standard population")
                self.population = {}
                for x in range(self.width + 1):
                    for y in range(self.height + 1):
                        self.population[(x, y)] = default_grid_population_at(x, y, self.width, self.height)
        else:
            # Standard map: Use similar population density (per grid square)
            self.population = {}
            for x in range(self.width + 1):
                for y in range(self.height + 1):
                    pop = default_grid_population_at(x, y, self.width, self.height)
                    self.population[(x, y)] = pop
        
        self._remove_population_on_water()
        if self.map_preset_name:
            from map_preset_loader import apply_preset_workplace_density
            try:
                apply_preset_workplace_density(self.map_preset_name, self.population, self.width, self.height)
            except Exception as e:
                import warnings
                warnings.warn(f"Workplace density adjustment failed for {self.map_preset_name}: {e}")
            from map_preset_loader import apply_preset_population_moves
            try:
                apply_preset_population_moves(self.map_preset_name, self.population, self.width, self.height)
            except Exception as e:
                import warnings
                warnings.warn(f"Population moves failed for {self.map_preset_name}: {e}")
            from map_preset_loader import apply_preset_start_population_shares
            try:
                apply_preset_start_population_shares(self.map_preset_name, self.population, self.width, self.height)
            except Exception as e:
                import warnings
                warnings.warn(f"Starting population shares failed for {self.map_preset_name}: {e}")

        self._scale_population_to_start_target()
        if self.map_preset_name:
            import population_areas
            try:
                population_areas.set_start(self, int(self.population_settings().get('base_year', 1830)))
            except Exception as e:
                import warnings
                warnings.warn(f"Starting population by town failed for {self.map_preset_name}: {e}")

        # Points removed in edit mode - never show or use these (persists for session)
        self._deleted_population_points = set()
        # The map's uninhabited land and special locations (airports, landmark towers...).
        if self.map_preset_name:
            try:
                from special_locations import apply_map_population_features
                apply_map_population_features(self, int(getattr(self, 'start_year', 1830) or 1830))
            except Exception as e:
                import warnings
                warnings.warn(f"Special locations failed for {self.map_preset_name}: {e}")

        # Cache for OSM rights of way
        self._osm_rights_of_way = None
        self._osm_bbox = None
        # Lazy cache for preset INITIAL_POPULATION land cells (avoids re-parsing preset file per point check)
        self._buildable_included_points: frozenset[tuple[int, int]] | None = None
        self._buildable_included_points_loaded = False

    def _remove_population_on_water(self) -> None:
        """Fill required land, drop excluded areas, and keep population off water.

        Water cells are dropped (people move to the nearest land cell).

        Runs on the final grid, after presets spread anchors onto neighbouring cells, which
        is what otherwise puts points in rivers and bays. Maps without real geography
        (the standard grid) have no water data and are left as they are.
        """
        preset_name = getattr(self, 'map_preset_name', None)
        if not preset_name or not self.population or not preset_has_water_areas(preset_name):
            return
        try:
            from map_preset_loader import convert_preset_grid_to_latlon
            from map_preset_utils import remove_water_population_cells
            bounds = get_map_bounds(preset_name) or {}
            if not all(k in bounds for k in ('min_lat', 'max_lat', 'min_lon', 'max_lon')):
                return
            w, h = self.width, self.height
            to_latlon = lambda gx, gy: convert_preset_grid_to_latlon(preset_name, gx, gy, bounds, w, h)
            preset = load_map_preset(preset_name)
            mask = get_preset_water_mask(preset_name)
            # A loaded game was cleaned when it was made (or first loaded): nothing to do unless
            # the map data has changed or people live somewhere new since.
            stamp = (preset_name, w, h, mask.data_stamp() if mask is not None else None, 'all land filled')
            checked = getattr(self, '_water_checked', None)
            if checked is not None and checked[0] == stamp and all(
                    pt in checked[1] for pt, pop in self.population.items() if pop):
                return
            # (shore cells, which have people on their land though their centre is water, stay as they are)
            deleted = getattr(self, '_deleted_population_points', None) or set()
            spots = dict(getattr(self, '_shore_spots', None) or {})
            shore = {c: self.population[c] for c in spots if self.population.get(c)}
            self.population = {c: n for c, n in self.population.items() if c not in shore}
            # Land a preset must cover even where its stored data has gaps.
            fill_fn = getattr(preset, 'population_fill_regions', None) if preset else None
            fill_regions = fill_fn() if callable(fill_fn) else None
            if fill_regions:
                from map_preset_utils import fill_population_in_regions
                self.population, _filled = fill_population_in_regions(
                    self.population, w, h, to_latlon, fill_regions, cache_key=f"{preset_name}_{w}x{h}",
                    mask=mask, uninhabited=getattr(preset, 'UNINHABITED_AREAS', ()),
                )
            # Areas a preset leaves out entirely.
            regions = getattr(preset, 'EXCLUDED_POPULATION_REGIONS', ()) if preset else ()
            if regions:
                from map_preset_utils import remove_population_in_regions
                self.population, _dropped = remove_population_in_regions(
                    self.population, to_latlon, regions, cache_key=f"{preset_name}_{w}x{h}", mask=mask,
                )
            self.population, _removed = remove_water_population_cells(
                self.population, to_latlon, cache_key=f"{preset_name}_{w}x{h}", mask=mask,
            )
            self.population.update(shore)
            for cell in deleted:
                self.population.pop(cell, None)
            # Any other land without people: 1 person in each cell.
            from map_preset_utils import fill_missing_land_cells
            self.population, more = fill_missing_land_cells(
                self.population, w, h, to_latlon, mask, excluded=regions,
                uninhabited=getattr(preset, 'UNINHABITED_AREAS', ()), skip=deleted, cache_key=f"{preset_name}_{w}x{h}",
            )
            self._shore_spots = {**spots, **more}   # {cell: where its land is} (drawn there)
            self._water_checked = (stamp, frozenset(self.population))
        except Exception as e:
            import warnings
            warnings.warn(f"Could not remove population on water: {e}")

    def is_point_in_buildable_area(self, x: float, y: float) -> bool:
        """Check if a grid point is within map bounds.

        Buildable-area zone restrictions (preset population cells) are not enforced here;
        water/street validation applies at line-build time instead.
        """
        gx, gy = int(round(x)), int(round(y))
        return 0 <= gx <= self.width and 0 <= gy <= self.height
    
    def get_tile_system(self):
        """Get the tile system for this map. Returns None if not initialized."""
        return self.tile_system
    
    def get_population(self, x, y) -> int:
        """Get the population at a specific location. Accepts int or float coordinates."""
        grid_x, grid_y = int(round(x)), int(round(y))
        direct = self.population.get((grid_x, grid_y))
        if direct is not None and int(direct) > 0:
            return int(direct)
        anchors = getattr(self, '_population_anchors', None)
        if anchors:
            from map_preset_utils import population_at_point_from_anchors
            return population_at_point_from_anchors(float(x), float(y), anchors)
        return int(direct or 0)
    
    def average_population_along(self, points: list, weigh=None) -> float:
        """The people per map cell now along a route, averaged over its length (``weigh``: the average
        of this function of them instead)."""
        import math
        points = [(float(p.x), float(p.y)) if hasattr(p, 'x') else (float(p[0]), float(p[1])) for p in points or []]
        total = weight = 0.0
        for (x1, y1), (x2, y2) in zip(points, points[1:]):
            length = math.hypot(x2 - x1, y2 - y1)
            n = max(1, int(math.ceil(length / 0.25)))
            for k in range(n):
                t = (k + 0.5) / n
                people = float(self.population.get((round(x1 + (x2 - x1) * t), round(y1 + (y2 - y1) * t)), 0) or 0)
                total += (weigh(people) if weigh else people) * length / n
            weight += length
        return total / weight if weight > 0 else 0.0

    def get_available_passengers(self, x: int, y: int, time_period: str = "off_peak") -> int:
        """Get available passengers at a location for a time period.
        
        Only a fraction of the population takes trips:
        - peak: highest
        - off_peak: medium
        - night: lowest
        """
        pop = self.get_population(x, y)
        participation_rates = {
            "peak": 0.25,
            "off_peak": 0.15,
            "night": 0.05,
        }
        rate = participation_rates.get(time_period, participation_rates["off_peak"])
        # Clamp and convert to int passengers available
        rate = max(0.0, min(1.0, float(rate)))
        return int(pop * rate)
    
    def _scale_population_to_start_target(self) -> None:
        """Scale the starting population so the map begins at its first milestone (the census
        figure for its base year): the year ends then grow it from there with no jump."""
        try:
            settings = self.population_settings()
            targets = settings.get('population_targets_by_year')
            if not targets:
                return
            target = population_target_for_year(targets, int(settings.get('base_year', min(targets))))
            total = sum(v for v in self.population.values() if v > 0)
            if total <= 0 or target <= 0:
                return
            factor = target / total
            for cell, value in self.population.items():
                if value > 0:
                    self.population[cell] = max(1, int(round(value * factor)))
        except Exception as e:
            import warnings
            warnings.warn(f"Scaling the starting population failed for {self.map_preset_name}: {e}")

    def population_settings(self) -> dict:
        """The map preset's population settings (growth targets...), else the defaults."""
        pop_settings = get_default_population_settings()
        if self.map_preset_name:
            preset = load_map_preset(self.map_preset_name)
            if preset:
                for attr in dir(preset):
                    if attr.endswith('_population_settings') and callable(getattr(preset, attr, None)):
                        try:
                            return getattr(preset, attr)()
                        except Exception:
                            pass
        return pop_settings

    def population_growth_factor(self, from_year: int, to_year: int) -> float:
        """How much the map's total population grows from one year to another (its milestone
        targets when it has them, else steady growth at its growth rate)."""
        if int(to_year) == int(from_year):
            return 1.0
        settings = self.population_settings()
        targets = settings.get('population_targets_by_year')
        decline = self.post_end_population_factor(int(to_year)) / self.post_end_population_factor(int(from_year))
        if targets:
            a = population_target_for_year(targets, int(from_year))
            b = population_target_for_year(targets, int(to_year))
            return b / a * decline if a > 0 else 1.0
        rate = float(settings.get('population_growth_rate', 0.02) or 0.0)
        return (1.0 + rate) ** (int(to_year) - int(from_year)) * decline

    def post_end_population_factor(self, year: int) -> float:
        """After the timeline's end year (a game with no end plays on) the population falls by
        POST_END_POPULATION_DECLINE_PER_YEAR every year: this is the share left in ``year``."""
        end = int(getattr(self, 'end_year', 2050) or 2050)
        if int(year) <= end:
            return 1.0
        from game_presets import POST_END_POPULATION_DECLINE_PER_YEAR
        return (1.0 - float(POST_END_POPULATION_DECLINE_PER_YEAR)) ** (int(year) - end)

    def update_population_over_time(self, current_year: int, event_population_change: float = 0.0,
                                    area_population_changes: dict = None, rng=None, ops=None):
        """Update population levels based on the current year.
        With counterfactual population every place grows as the map does, and only what is there makes it grow
        faster or slower: its streets, its lines, how crowded it is (growth_bonus). Otherwise areas also have
        growth of their own: a slowly drifting lean, and towns their census history (population_areas).
        event_population_change: additional percentage change from events (e.g., 0.05 for 5% increase)
        area_population_changes: {event name: area change} from the game's events (extra growth
        in some boroughs or boxes); looked up from the game when not given.
        rng: random numbers to use instead of the shared ones (forecasts).
        ops: the game's Operations, which knows how fast and often the lines run (None: as without lines)."""
        if rng is None:
            import random as rng
        
        # Get population settings from preset or use standard
        pop_settings = get_default_population_settings()
        if self.map_preset_name:
            preset = load_map_preset(self.map_preset_name)
            if preset:
                for attr in dir(preset):
                    if attr.endswith('_population_settings') and callable(getattr(preset, attr, None)):
                        try:
                            pop_settings = getattr(preset, attr)()
                            break
                        except Exception:
                            pass
        
        # Special locations follow their own schedule: out before growth, back in at the end.
        from special_locations import add_special_location_population, apply_uninhabited_areas, \
            open_special_locations, remove_special_location_population
        remove_special_location_population(self)

        # Base year for population growth
        base_year = pop_settings['base_year']
        years_passed = current_year - base_year
        
        # Growth factor: use milestone targets for fluid rate when available (realistic growth)
        if years_passed <= 0:
            growth_factor = 1.0
        elif pop_settings.get('population_targets_by_year'):
            # Derive growth from targets so population hits milestones at a fluid rate
            targets = pop_settings['population_targets_by_year']
            years = sorted(targets.keys())
            if current_year <= years[0]:
                growth_factor = 1.0
            else:
                # target_prev = interpolated target for (current_year - 1)
                # target_curr = interpolated target for current_year
                # growth_factor = target_curr / target_prev
                def target_at_year(y):
                    return population_target_for_year(targets, y) * self.post_end_population_factor(y)
                target_prev = target_at_year(current_year - 1)
                target_curr = target_at_year(current_year)
                growth_factor = target_curr / target_prev if target_prev > 0 else 1.0
        else:
            # Fallback: exponential growth for maps without targets
            base_growth_rate = pop_settings['population_growth_rate']
            min_var, max_var = pop_settings['population_variation']
            growth_rate = base_growth_rate + rng.uniform(min_var, max_var)
            growth_factor = 1.0 + growth_rate
        
        # Train stations, and less the stops of long bus and ferry lines: the towns that spring up around
        # them in empty country (growth_bonus).
        from growth_bonus import TOWN_GROWTH, strong_stops, town_people
        town_pull, rail_pull = {}, {}
        for strength, points in strong_stops(list(self.lines.values()), self.miles_per_grid_unit()).items():
            for cell, w in station_area_weights(points, self.population, self.miles_per_grid_unit()).items():
                town_pull[cell] = max(town_pull.get(cell, 0.0), strength * w)
                if strength >= 1.0:   # (trains)
                    rail_pull[cell] = max(rail_pull.get(cell, 0.0), w)
        everyone = max(1, sum(self.population.values()))
        station_towns = self.__dict__.setdefault('_station_towns', {})   # {cell: its townspeople's share of the map's}
        no_town = getattr(self, '_uninhabited_cell_caps', None) or {}
        station_lifts = self._station_lift_record()
        # Streets open by now in each place (growth_bonus: people settle along them too).
        from growth_bonus import (OPENING_GROWTH, ROAD_MAX_LIFT, STATION_MAX_LIFT, TOWN_NEWCOMERS, declining_areas, extra_growth,
                                  keep_real_lift, least_growth, lift_step, road_share, room_to_grow, station_share, street_counts,
                                  street_miles, street_settlers)
        # What the streets and the lines of each place add to the people it can get to (travel_access).
        from travel_access import growth_strengths
        by_streets, by_lines = (growth_strengths(ops, self, current_year, street_counts(self, current_year))
                                if years_passed > 0 else ({}, {}))
        # {cell: the most its lines have done for it so far}: it grows once when they do more. (A game saved
        # before this was kept has had that growth.)
        served = self.__dict__.get('_station_served')
        if served is None:
            served = self._station_served = {c: station_share(s) for c, s in by_lines.items()} if station_lifts else {}
        standing_miles, new_miles = street_miles(self, current_year) if rail_pull and years_passed > 0 else ({}, {})
        cell_miles = self.miles_per_grid_unit()
        road_lifts = self.__dict__.setdefault('_road_lifts', {})
        
        import math
        max_pop = pop_settings.get('max_population_per_location', None)
        max_pop_int = int(max_pop) if max_pop is not None else None
        min_pop = pop_settings.get('min_population_per_location', 0)
        min_var, max_var = pop_settings['location_growth_variation']
        event_multiplier = (1.0 + event_population_change) if event_population_change != 0.0 else 1.0
        if event_multiplier < 1.0 and (pop_settings.get('population_targets_by_year')
                                       or not self.map_preset_name or self.map_preset_name == DEFAULT_PRESET_NAME):
            event_multiplier = 1.0   # (the map's total follows its targets below: a fall everywhere changes nothing)

        # Get area-specific population changes from events (if preset map)
        if area_population_changes is None:
            area_population_changes = {}
        if not area_population_changes and self.map_preset_name and self.map_preset_name != DEFAULT_PRESET_NAME:
            try:
                if hasattr(self, '_game') and hasattr(self._game, 'event_system'):
                    event_effects = self._game.event_system.get_combined_effects(current_year)
                    area_population_changes = event_effects.get('area_population_changes', {})
            except Exception:
                pass

        # Get bounds for coordinate conversion (if preset map)
        bounds = get_map_bounds(self.map_preset_name) if self.map_preset_name else None
        if bounds and all(k in bounds for k in ('min_lat', 'max_lat', 'min_lon', 'max_lon')):
            min_lat = bounds['min_lat']
            max_lat = bounds['max_lat']
            min_lon = bounds['min_lon']
            max_lon = bounds['max_lon']
            point_area_map = getattr(self, '_preset_point_area_map_cache', None)
            if point_area_map is None and self.map_preset_name:
                from map_preset_loader import get_preset_point_area_map
                point_area_map = get_preset_point_area_map(self.map_preset_name)
                try:
                    self._preset_point_area_map_cache = point_area_map
                except Exception:
                    pass
            elif point_area_map is None:
                point_area_map = {}
        else:
            min_lat = max_lat = min_lon = max_lon = None
            point_area_map = {}

        # Points removed in edit mode - never update these (they must stay removed)
        deleted = getattr(self, '_deleted_population_points', set()) or set()

        # Iterate over items() for better performance (single dict lookup per iteration)
        swing = getattr(self, '_growth_swing', None)
        if swing is None:
            swing = self._growth_swing = {}
        own_rates = not getattr(self, '_population_centers', None)
        growth_field = drifting_growth_field(swing, rng, min_var, max_var) if own_rates else lambda x, y: 1.0
        pop_items = list(self.population.items())
        # The swing moves people between areas; it does not change the map's growth (the
        # targets set that), so it is measured against the people-weighted average lean.
        swing_people = swing_sum = 0.0
        leans = {}
        for (x, y), current_pop in pop_items:
            if current_pop > 0 and (x, y) not in deleted:
                swing_people += current_pop
                lean = leans[(x, y)] = growth_field(x, y)
                swing_sum += current_pop * lean
        swing_mean = swing_sum / swing_people if swing_people > 0 and swing_sum > 0 else 1.0
        # Maps with a census history by town: each town has its own growth, the swing only moves
        # people inside it, and part of its new people settle where there are still few.
        import population_areas
        import counterfactual_population
        if not self.__dict__.get('_real_lifts'):
            counterfactual_population.correct_lifts(self, current_year - 1)
            self._real_lifts = True
        area_of, area_growth = (population_areas.growth(self, current_year)
                                if years_passed > 0 and own_rates else (None, None))
        area_people, area_lean, area_cells, no_houses = {}, {}, {}, None
        grown, area_after, street_people = {}, {}, {}
        settled_now = {}               # {cell: the people its railroad town gets}
        area_side, declines = declining_areas(self, current_year, rng) if years_passed > 0 else (1, {})
        in_decline = {}                # {cell: the people left in it}
        shrinking = set()              # (cells an event takes people from)
        lifted = {}                    # {cell: (its people without this year's lifts, streets' lift, lines')}
        if area_of is not None:
            from special_locations import uninhabited_checker
            limit = uninhabited_checker(self)
            no_houses = {c for c, p in pop_items if p > 0 and limit is not None and limit(*c) is not None}
            for cell, current_pop in pop_items:
                area = area_of.get(cell)
                if area is None or current_pop <= 0 or cell in deleted or cell in no_houses:
                    continue
                area_people[area] = area_people.get(area, 0.0) + current_pop
                area_lean[area] = area_lean.get(area, 0.0) + current_pop * leans[cell]
                area_cells[area] = area_cells.get(area, 0) + 1
            decline = self.post_end_population_factor(current_year) / self.post_end_population_factor(current_year - 1)
        for (x, y), current_pop in pop_items:
            if (x, y) in deleted:
                continue  # Never add population back to edit-mode-removed points
            if current_pop == 0:
                continue

            lean = leans.get((x, y))
            if lean is None:
                lean = growth_field(x, y)

            # Calculate area-specific multiplier for this point
            area_multiplier = 1.0
            if self.map_preset_name and area_population_changes and min_lat is not None:
                # Convert grid coordinates to lat/lon
                lat = min_lat + (y / self.height) * (max_lat - min_lat)
                lon = min_lon + (x / self.width) * (max_lon - min_lon)
                
                # Check each area-specific event
                for event_name, area_change in area_population_changes.items():
                    if 'boroughs' in area_change:
                        # Check if point is in affected borough
                        point_borough = point_area_map.get((x, y), {}).get('borough', 'Unknown')
                        if point_borough in area_change['boroughs']:
                            area_multiplier *= (1.0 + area_change['change_percent'])
                    elif 'bounds_list' in area_change and area_of is not None:
                        pass   # (a historical growth period: the town's own census history has it)
                    elif 'bounds_list' in area_change:
                        # Several boxes (an area that is not a rectangle): inside any one counts once
                        if any(b['min_lat'] <= lat <= b['max_lat'] and b['min_lon'] <= lon <= b['max_lon']
                               for b in area_change['bounds_list']):
                            area_multiplier *= (1.0 + area_change['change_percent'])
                    elif 'bounds' in area_change:
                        # Check if point is in affected bounds
                        bounds = area_change['bounds']
                        if (bounds['min_lat'] <= lat <= bounds['max_lat'] and
                            bounds['min_lon'] <= lon <= bounds['max_lon']):
                            area_multiplier *= (1.0 + area_change['change_percent'])
            
            if area_multiplier < 1.0:
                shrinking.add((x, y))
            own_growth = growth_factor * lean / swing_mean
            settled = 1.0
            area = area_of.get((x, y)) if area_of is not None and (x, y) not in no_houses else None
            if area is not None:
                people = area_people[area]
                own_growth = area_growth[area] * decline * lean * people / area_lean[area]
                more = area_growth[area] * decline - 1.0
                if more > 0:
                    share = population_areas.SPREAD_SHARE
                    even = people / area_cells[area] / current_pop
                    settled = (1.0 + more * (1.0 - share + share * even)) / (1.0 + more)
            if years_passed <= 0:
                location_growth = growth_factor * event_multiplier * area_multiplier
            else:
                location_growth = own_growth * settled * event_multiplier * area_multiplier

            # Prevent pathological growth from blowing up simulation (and runtime)
            if not math.isfinite(location_growth) or location_growth < 0:
                location_growth = 1.0
            
            loss = declines.get((x // area_side, y // area_side), 0.0) if declines and area is None else 0.0
            if loss:                       # (a stagnating area: people leave)
                location_growth = min(location_growth, 1.0 - loss)
            roads, stations = road_share(by_streets.get((x, y), 0.0)), station_share(by_lines.get((x, y), 0.0))
            if roads or stations:   # (people settle near stations and along streets, until a place fills up)
                for_streets, for_stations = extra_growth(
                    min(own_growth, 1.0 - loss) - 1.0 if loss else own_growth - 1.0, roads, stations)
                room = room_to_grow(current_pop, cell_miles)
                for_streets, for_stations = for_streets * room, for_stations * room
                plain, lift, line_lift = current_pop * location_growth, 1.0, 1.0
                if for_streets > 0:
                    lift = lift_step(road_lifts, (x, y), ROAD_MAX_LIFT * roads, 1.0 + for_streets)
                    if area is not None:   # (a town's history has its streets: they move people inside it only)
                        street_people[area] = street_people.get(area, 0.0) + current_pop * location_growth * (lift - 1.0)
                    location_growth *= lift
                if stations:
                    better = stations - served.get((x, y), 0.0)
                    if better > 0:     # (new or better lines: people move in at once)
                        served[(x, y)] = stations
                        for_stations += rng.uniform(*OPENING_GROWTH) * better * room
                    line_lift = lift_step(station_lifts, (x, y), STATION_MAX_LIFT * stations, 1.0 + for_stations)
                    location_growth *= line_lift
                if lift * line_lift > 1.0:
                    lifted[(x, y)] = plain, lift, line_lift
                town = town_pull.get((x, y), 0.0) * stations   # (no town where the trains lead nowhere)
                if town and (x, y) not in no_town and years_passed > 0:
                    settlers = TOWN_GROWTH * (town_people(
                        town, everyone, cell_miles, STATION_AREA_SCALE_MILES) - current_pop)
                    settlers = max(0.0, settlers) + street_settlers(   # (its streets bring people too)
                        standing_miles.get((x, y), 0.0), new_miles.get((x, y), 0.0), rail_pull.get((x, y), 0.0) * stations,
                        current_pop, cell_miles)
                    if settlers > 0:
                        location_growth += settlers / current_pop
                        settled_now[(x, y)] = settlers
                        station_towns[(x, y)] = station_towns.get((x, y), 0.0) + settlers / everyone

            if loss and location_growth < 1.0:
                in_decline[(x, y)] = current_pop * location_growth
            if area is not None:
                grown[(x, y)] = current_pop * location_growth, area
                area_after[area] = area_after.get(area, 0.0) + current_pop * own_growth * settled * event_multiplier * area_multiplier
                continue
            # (rounded up as often as its fraction says: else places with few people would never grow)
            new_pop = max(min_pop, 1, int(current_pop * location_growth + rng.random()))
            if max_pop_int is not None:
                new_pop = min(max_pop_int, new_pop)
            
            self.population[(x, y)] = new_pop
        
        for cell, (people, area) in grown.items():
            extra = street_people.get(area, 0.0)
            people *= area_after[area] / (area_after[area] + extra) if area_after[area] > 0 else 1.0
            new_pop = max(min_pop, 1, int(people + rng.random()))
            self.population[cell] = min(max_pop_int, new_pop) if max_pop_int is not None else new_pop

        # Scale total population to match the map's historical targets (fluid interpolation)
        current_total = sum(self.population.values())
        if current_total > 0:
            scale_factor = 1.0
            if pop_settings.get('population_targets_by_year'):
                targets = pop_settings['population_targets_by_year']
                years = sorted(targets.keys())
                target = int(population_target_for_year(targets, current_year)
                             * self.post_end_population_factor(current_year))
                scale_factor = target / current_total
            elif (self.map_preset_name == DEFAULT_PRESET_NAME or not self.map_preset_name):
                # Scale by map size: reference 100x75; total proportional to area
                ref_area = 100 * 75
                map_area = self.width * self.height
                # Base total at ref size grows over time (2% from 1830)
                years_passed = max(0, current_year - base_year)
                ref_total = int(pop_settings.get('total_population_1830', 100000) * ((1.02) ** years_passed))
                target = int(ref_total * map_area / ref_area * self.post_end_population_factor(current_year))
                scale_factor = target / current_total
            # Every place grows at least a little (or shrinks a little more than the map, when that shrinks): only
            # what is above that is scaled, else places near stations would take people from everywhere at once.
            # (Not places an event empties, nor towns with a census history of their own, which may shrink.)
            least = {}
            before = sum(people for cell, people in pop_items if people > 0 and cell not in deleted)
            slow = least_growth(before, current_total * scale_factor) if years_passed > 0 else 0.0
            if slow != 0:
                least = {cell: people * (1.0 + slow) for cell, people in pop_items
                         if people > 0 and cell not in deleted and cell not in grown and cell not in shrinking}
                least.update(in_decline)
                above = sum(max(0.0, self.population[cell] - settled_now.get(cell, 0.0) - people) for cell, people in least.items())
                to_towns = sum(settled_now.get(cell, 0.0) for cell in least)
                others = sum(people for cell, people in self.population.items() if cell not in least)
                left = current_total * scale_factor - sum(least.values())
                if above + others > 0 and left > 0:
                    town_share = min(1.0, TOWN_NEWCOMERS * left / to_towns) if to_towns > 0 else 0.0
                    scale_factor = (left - to_towns * town_share) / (above + others)
                else:
                    least = {}
            if scale_factor != 1.0 and scale_factor > 0:
                for (x, y) in self.population:
                    if (x, y) in deleted:
                        continue  # Never scale deleted points
                    if self.population[(x, y)] > 0:
                        if (x, y) in in_decline and least:
                            continue
                        low = least.get((x, y))
                        people = (self.population[(x, y)] * scale_factor if low is None
                                  else low + settled_now.get((x, y), 0.0) * town_share
                                  + max(0.0, self.population[(x, y)] - settled_now.get((x, y), 0.0) - low) * scale_factor)
                        if low is not None and (x, y) in lifted:
                            plain, *steps = lifted[(x, y)]
                            got = people - settled_now.get((x, y), 0.0) * town_share
                            without = low + max(0.0, plain - low) * scale_factor
                            keep_real_lift((road_lifts, station_lifts), (x, y), steps,
                                           math.log(max(1.0, got / without)) / math.log(steps[0] * steps[1]))
                        new_val = max(min_pop, 1, int(people + rng.random()))
                        if max_pop_int is not None:
                            new_val = min(max_pop_int, new_val)
                        self.population[(x, y)] = new_val
        apply_uninhabited_areas(self)
        open_special_locations(self, current_year)
        add_special_location_population(self, current_year)
    
    def get_lines_by_name(self):
        return self.lines

    def get_roads(self):
        return self.roads

    def miles_per_grid_unit(self) -> float:
        """Real-world miles per grid cell (1.0 on maps without geography)."""
        cached = getattr(self, '_miles_per_grid_unit', None)
        if cached is None:
            from map_preset_loader import get_preset_miles_per_grid_unit
            try:
                cached = float(get_preset_miles_per_grid_unit(getattr(self, 'map_preset_name', None)))
            except Exception:
                cached = 1.0
            self._miles_per_grid_unit = cached
        return cached

    def apply_distance_scale_to_lines(self) -> None:
        """Give every line this map's miles-per-cell (used for travel times)."""
        scale = self.miles_per_grid_unit()
        for line in self.lines.values():
            line.miles_per_grid_unit = scale

    def add_line(self,
                 the_line: Line):
        self.lines[the_line.name] = the_line
        the_line.miles_per_grid_unit = self.miles_per_grid_unit()
        # (People settle near its stations once it runs: update_population_over_time.)

    def _station_lift_record(self) -> dict:
        """{cell: how many times stations have grown it so far} (see growth_bonus.lift_step)."""
        lifts = getattr(self, '_station_lifts', None)
        if lifts is None:
            lifts = self._station_lifts = {}
        return lifts

    def delete_line(self,
                    the_line: Line):
        # Remove stations that only served this line from the map (e.g. when player eliminated)
        line_name = the_line.name
        stations = list(the_line.get_stations() if hasattr(the_line, 'get_stations') else getattr(the_line, 'stations', []))
        if hasattr(self, 'stations') and self.stations:
            for station in stations:
                line_names = list(station.get_line_names() if hasattr(station, 'get_line_names') else getattr(station, 'line_names', []))
                if line_name in line_names:
                    line_names_after = [ln for ln in line_names if ln != line_name]
                    if hasattr(station, 'line_names'):
                        station.line_names = line_names_after
                    if not line_names_after and station in self.stations:
                        self.stations.remove(station)
                if hasattr(the_line, 'remove_station'):
                    the_line.remove_station(station)
        del self.lines[the_line.name]
    
    def get_osm_rights_of_way(self) -> list:
        if not self.use_osm or not self.osm_integration:
            return []
        
        import math
        bounds = get_map_bounds(self.map_preset_name) if self.map_preset_name else None
        if bounds and all(k in bounds for k in ('min_lat', 'max_lat', 'min_lon', 'max_lon')):
            min_lat = bounds['min_lat']
            max_lat = bounds['max_lat']
            min_lon = bounds['min_lon']
            max_lon = bounds['max_lon']
        else:
            center_lat = self.map_center_lat if self.map_center_lat is not None else 0.0
            center_lon = self.map_center_lon if self.map_center_lon is not None else 0.0
            lat_span = (self.height / 2) / 111.0
            lon_deg_per_km = 111.0 * math.cos(math.radians(center_lat))
            if lon_deg_per_km == 0:
                lon_deg_per_km = 111.0
            lon_span = (self.width / 2) / lon_deg_per_km
            min_lat = center_lat - lat_span
            max_lat = center_lat + lat_span
            min_lon = center_lon - lon_span
            max_lon = center_lon + lon_span
        
        # Check cache
        bbox_key = (min_lat, min_lon, max_lat, max_lon)
        if self._osm_rights_of_way is not None and self._osm_bbox == bbox_key:
            return self._osm_rights_of_way
        
        try:
            import time
            start_time = time.time()
            # Use shorter timeout for line creation to prevent UI freeze
            original_timeout = self.osm_integration.timeout
            self.osm_integration.timeout = OSM_SETTINGS['quick_timeout']
            rights_of_way = self.osm_integration.get_available_rights_of_way(
                min_lat, min_lon, max_lat, max_lon
            )
            self.osm_integration.timeout = original_timeout  # Restore original timeout
            elapsed = time.time() - start_time
            
            # If query took too long, return empty to prevent future freezes
            if elapsed > OSM_SETTINGS['max_timeout_seconds']:
                return []
            
            self._osm_rights_of_way = rights_of_way
            self._osm_bbox = bbox_key
            return rights_of_way
        except Exception:
            # On any error, return empty list but don't disable OSM completely
            # This allows the map to still work without OSM snapping
            return []
    
    def find_nearest_right_of_way(self, x: int, y: int) -> dict:
        if not self.use_osm or not self.osm_integration:
            return None
        
        center_lat = self.map_center_lat if self.map_center_lat is not None else 0.0
        center_lon = self.map_center_lon if self.map_center_lon is not None else 0.0
        lat, lon = self.osm_integration.convert_grid_to_latlon(
            x, y, center_lat, center_lon, max(self.width, self.height)
        )
        
        # Get rights of way
        ways = self.get_osm_rights_of_way()
        if not ways:
            return None
        
        # Find nearest
        nearest = self.osm_integration.find_nearest_way(lat, lon, ways, max_distance_km=1.0)
        return nearest


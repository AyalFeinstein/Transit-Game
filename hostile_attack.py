"""The "Hostile Attack" disaster: it wrecks everything within a small circle and drives people out.

Where it strikes: a special location open at the time (special_locations), with a chance of
``special_location_chance`` for each one open up to ``special_location_max_chance`` (its settings
in game_presets.RARE_DISASTER_TYPES), else a populated place, crowded ones much more often. Every stretch of track inside the circle is cut (each owner gets a repair
job for it), the stations there close until it is repaired, and people leave, most at the centre.
"""
import math

RECOVERY_YEARS = 10   # a special location's own crowd is back to normal after this many years


def choose_target(game_map, year: int, settings: dict, rng) -> tuple:
    """((x, y), special location or None) for an attack in ``year``; (None, None) on an empty map."""
    from special_locations import active_locations, latlon_to_grid
    places = [(loc, latlon_to_grid(game_map, float(loc['lat']), float(loc['lon'])))
              for loc, _people in active_locations(game_map, year)]
    places = [(loc, at) for loc, at in places if at is not None
              and 0 <= at[0] <= game_map.width and 0 <= at[1] <= game_map.height]
    if places and rng.random() < min(float(settings.get('special_location_max_chance', 0) or 0),
                                     len(places) * float(settings.get('special_location_chance', 0) or 0)):
        loc, at = rng.choice(places)
        return at, loc
    cells = [(cell, people) for cell, people in (game_map.population or {}).items() if people > 0]
    if not cells:
        return None, None
    cell = rng.choices([c for c, _p in cells], weights=[float(p) ** 2 for _c, p in cells])[0]
    return (float(cell[0]), float(cell[1])), None


def _inside_part(a, b, centre, radius: float):
    """(start, end), 0-1, of the part of the segment a-b inside the circle, or None."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    fx, fy = a[0] - centre[0], a[1] - centre[1]
    qa, qb, qc = dx * dx + dy * dy, 2 * (fx * dx + fy * dy), fx * fx + fy * fy - radius * radius
    if qa <= 0:
        return None
    disc = qb * qb - 4 * qa * qc
    if disc <= 0:
        return None
    root = math.sqrt(disc)
    lo, hi = max(0.0, (-qb - root) / (2 * qa)), min(1.0, (-qb + root) / (2 * qa))
    return (lo, hi) if hi - lo > 1e-9 else None


def _cut_line(line, centre, radius: float) -> bool:
    """Mark the line's track inside the circle destroyed. Edges that run on beyond it are split
    at its rim, so only the part inside is lost. True if any was hit."""
    import operations as o
    route = [o._normalize_route_point(p) for p in line.get_route() or []]
    destroyed = o._get_line_destroyed_edges(line)
    levels = list(getattr(line, 'elevation_levels', None) or [])
    upkeep = getattr(line, 'ground_upkeep', None)
    points, new_levels, hit = route[:1], [], []
    for i, (a, b) in enumerate(zip(route, route[1:])):
        level = levels[i] if i < len(levels) else 'street'
        inside = _inside_part(a, b, centre, radius)
        edge = o._normalize_route_edge(a, b)
        pieces = [a, b]
        if inside is not None and edge not in destroyed:
            length = math.hypot(b[0] - a[0], b[1] - a[1])
            for t in inside:   # (a rim close to the edge's end: the end itself)
                p = o._normalize_route_point((a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])))
                if t * length > 0.06 and (1 - t) * length > 0.06:
                    pieces.insert(-1, p)
            middle = [(a[0] + (inside[0] + inside[1]) / 2 * (b[0] - a[0])),
                      (a[1] + (inside[0] + inside[1]) / 2 * (b[1] - a[1]))]
            hit.append(min(zip(pieces, pieces[1:]), key=lambda e: abs(
                math.hypot(e[0][0] - middle[0], e[0][1] - middle[1])
                + math.hypot(e[1][0] - middle[0], e[1][1] - middle[1])
                - math.hypot(e[1][0] - e[0][0], e[1][1] - e[0][1]))))
            if len(pieces) > 2:
                if upkeep and edge in upkeep:
                    for p, q in zip(pieces, pieces[1:]):
                        upkeep[o._normalize_route_edge(p, q)] = upkeep[edge]
                o._record_built_long_edges(line, pieces)
        points += pieces[1:]
        new_levels += [level] * (len(pieces) - 1)
    if not hit:
        return False
    if len(points) != len(route):
        line.route = points
        if levels:
            line.elevation_levels = new_levels
    for p, q in hit:
        o._mark_line_edges_destroyed(line, [p, q])
    return True


def _empty_area(game_map, year: int, centre, radius: float, loss: float) -> int:
    """People leave the circle: ``loss`` of them at its centre, half that share at its rim. Special
    locations inside lose the same share, and get it back over RECOVERY_YEARS. Returns how many left."""
    from special_locations import (add_special_location_population, footprint_cells, map_special_locations,
                                   remove_special_location_population)
    population = game_map.population
    cells = {c: math.hypot(c[0] - centre[0], c[1] - centre[1]) for c in population}
    near = {c: d for c, d in cells.items() if d <= radius}
    if not near and cells:
        nearest = min(cells, key=cells.get)
        near = {nearest: 0.0}
    before = sum(population[c] for c in near)
    had_special = getattr(game_map, '_special_locations_year', None)
    remove_special_location_population(game_map)
    for c, d in near.items():
        population[c] = max(min(1, population[c]), int(population[c] * (1.0 - loss * (1.0 - 0.5 * d / max(1e-9, radius)))))
    hurt = dict(getattr(game_map, '_attacked_locations', None) or {})
    for loc in map_special_locations(game_map):
        if any(c in near for c in footprint_cells(game_map, loc)):
            hurt[loc.get('name')] = (int(year), float(loss))
    game_map._attacked_locations = hurt
    if had_special is not None:
        add_special_location_population(game_map, had_special)
    return max(0, int(before - sum(population[c] for c in near)))


def remaining_share(game_map, loc: dict, year: int) -> float:
    """The part of a special location's crowd that is there in ``year`` (1 unless attacked lately)."""
    struck = (getattr(game_map, '_attacked_locations', None) or {}).get(loc.get('name'))
    if not struck:
        return 1.0
    since, loss = struck
    return 1.0 - float(loss) * max(0.0, min(1.0, 1.0 - (int(year) - int(since)) / RECOVERY_YEARS))


def strike(ops, event, year: int, rng=None) -> dict:
    """Carry the attack out. Returns {'place', 'damaged_lines', 'damaged_stations', 'people_lost'}."""
    import random
    from game_presets import RARE_DISASTER_TYPES
    from geo_naming import neighborhood_at
    from special_locations import location_name
    rng = rng or random
    settings = RARE_DISASTER_TYPES[event.disaster_type]
    game_map = ops.get_map()
    out = {'place': '', 'damaged_lines': [], 'damaged_stations': [], 'people_lost': 0}
    centre, loc = choose_target(game_map, year, settings, rng)
    if centre is None:
        return out
    radius = float(settings.get('radius_miles', 0.5)) / max(1e-6, float(game_map.miles_per_grid_unit()))
    if loc is not None:
        out['place'] = location_name(loc, year)
    else:
        try:
            out['place'] = neighborhood_at(game_map, *centre) or ''
        except Exception:
            out['place'] = ''
    for name, line in list((ops.get_map_lines() or {}).items()):
        if not _cut_line(line, centre, radius):
            continue
        ops.queue_line_repairs(line)   # (one job for lines that share the track)
        line._disaster_damaged, line._disaster_damage_year = True, year
        line._disaster_type = event.disaster_type
        out['damaged_lines'].append(name)
    for station in getattr(game_map, 'stations', None) or []:
        if math.hypot(station.get_x() - centre[0], station.get_y() - centre[1]) <= radius:
            station._disaster_damaged, station._disaster_damage_year = True, year
            station._disaster_type = event.disaster_type
            out['damaged_stations'].append(station.name)
    out['people_lost'] = _empty_area(game_map, year, centre, radius, float(settings.get('area_population_loss', 0) or 0))
    out['centre'], out['radius'] = centre, radius
    return out

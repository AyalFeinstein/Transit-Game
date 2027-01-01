"""
Game AI for computer-controlled players.
Map-agnostic and vehicle-agnostic: works with any map preset and any trainsets in the registry.
AI always strives to make profit and never remains idle with no assets.
Uses population points ordered highest-to-lowest and profit-based scoring.
OSM/street presets: score endpoint pairs near population centers, then street-route between them.
Extends existing lines sparingly (2-5 per turn). Always completes lines under construction.
Designed to complete within the per-turn time budget (see AI_TURN_TIME_BUDGET_SEC).

Win criterion: first positive annual net during turns 5–15, then mostly positive nets through calendar year 1900.
AI money fluctuation: AIs often alternate between large gains and losses because:
- Lumpy revenue: lines earn nothing until construction completes; then revenue jumps.
- Taxes and maintenance: annual costs (maintenance, workers, taxes) are paid each year.
- Investment timing: AI spends on construction/extension in one year; revenue arrives in later years.
- Worker costs: renting engineers/construction workers is a large upfront cost.
- Government funding: lobby success or failure causes sudden swings.
"""

import logging
import random
import math
import re
import ai_clock
from typing import Optional

from game_presets import FERRY_LENGTH_COST_PER_UNIT, line_construction_cost_factor, AI_BOOTSTRAP_TURNS, AI_DEFAULT_DIFFICULTY, AI_DEFAULT_FOCUS, AI_EARLY_GROWTH_YEARS, AI_EARLY_PAYBACK_YEARS, AI_FOCUSES, AI_MAX_STRAIGHT_LAND_SEGMENT_GRID, AI_SECOND_LINE_BUILD_CHANCE_MIN, AI_SECOND_LINE_BUILD_CHANCE_MAX, AI_SUSTAINED_PROFIT_PAYBACK_YEARS, STARTING_MONEY
from money_format import fmt_money

logger = logging.getLogger(__name__)

# Target duration for one AI turn (orchestrators may pass deadline_sec up to this cap).
AI_TURN_TIME_BUDGET_SEC = 45.0
# Real seconds per second of the AI turn clock: every limit in this file is in clock seconds, so
# this one number makes all AI turns shorter or longer (0.13: a 45 s budget takes 6 s).
AI_CLOCK_REAL_SECONDS = 0.13


class AIIdleTurnError(RuntimeError):
    """Raised when a living AI would finish a turn with zero actions (debug invariant)."""


class AIStreetComplianceError(AIIdleTurnError):
    """Raised in debug mode when an AI cannot build OSM street-following lines."""


def _ai_map_uses_street_build(game_map, preset=None) -> bool:
    """True when AI must build along preset street/road polylines (not display-only OSM tiles)."""
    preset_name = getattr(game_map, 'map_preset_name', None) if game_map else None
    if preset is None and preset_name:
        try:
            from map_preset_loader import load_map_preset
            preset = load_map_preset(preset_name)
        except Exception:
            preset = None
    if preset and hasattr(preset, 'get_road_segment_points_for_ai'):
        return True
    if preset_name:
        from map_preset_loader import preset_has_road_support
        return preset_has_road_support(preset_name)
    return False


def _preset_requires_street_polylines(game_map, preset=None) -> bool:
    """True when AI line building must follow OSM/street polylines (no population-point fallback)."""
    return _ai_map_uses_street_build(game_map, preset)


def _format_street_route_failure_message(ops, player, game_map, current_year, preset=None) -> str:
    """Detailed explanation when an OSM/street-polyline map has no buildable corridor."""
    return _build_street_compliance_error_message(ops, player, game_map, current_year, preset=preset)


def _ai_clear_street_compliance_trace(ops, player) -> None:
    if ops is None:
        return
    pname = player.get_name() if hasattr(player, 'get_name') else getattr(player, 'name', 'AI')
    traces = getattr(ops, '_ai_street_compliance_traces', None)
    if traces is None:
        ops._ai_street_compliance_traces = {}
        traces = ops._ai_street_compliance_traces
    traces[pname] = []


def _ai_note_street_compliance_issue(ops, player, reason: str) -> None:
    if ops is None or not reason:
        return
    pname = player.get_name() if hasattr(player, 'get_name') else getattr(player, 'name', 'AI')
    traces = getattr(ops, '_ai_street_compliance_traces', None)
    if traces is None:
        ops._ai_street_compliance_traces = {}
        traces = ops._ai_street_compliance_traces
    bucket = traces.setdefault(pname, [])
    if reason not in bucket:
        bucket.append(reason)


def _build_street_compliance_error_message(
    ops, player, game_map, current_year, preset=None,
) -> str:
    """Human-readable diagnosis when OSM street-building rules block all AI line options."""

    pname = player.get_name() if hasattr(player, 'get_name') else getattr(player, 'name', 'AI')
    preset_name = getattr(game_map, 'map_preset_name', None) or 'unknown'
    map_w = getattr(game_map, 'width', 100) or 100
    map_h = getattr(game_map, 'height', 75) or 75
    money = int(ops.get_player_money(player)) if ops and hasattr(ops, 'get_player_money') else 0
    existing = 0
    if ops:
        try:
            existing = len(_get_existing_line_routes_for_overlap(ops, game_map))
        except Exception:
            existing = 0
    street_data = _ai_osm_street_routing_data_available(game_map, preset_name)
    index_cells = 0
    roads_in_bounds = 0
    road_files = []
    road_fix_hint = []
    try:
        from map_preset_loader import get_preset_road_utils
        road_utils = get_preset_road_utils(game_map)
        road_utils._build_road_spatial_index(game_map)
        index_cells = len(getattr(road_utils, '_ROAD_SPATIAL_INDEX', None) or {})
        roads_in_bounds = len(
            road_utils._get_roads_in_map_bounds(game_map, road_utils._get_bounds(game_map, None))
        )
        road_files = list(road_utils.road_data_files_status())
        road_fix_hint = list(road_utils.ROAD_DATA_FIX_HINT)
    except Exception:
        pass
    trace = []
    if ops is not None:
        traces = getattr(ops, '_ai_street_compliance_traces', None) or {}
        trace = list(traces.get(pname, []) or [])
    lines = [
        f"{pname} could not comply with OSM street-building rules in year {current_year} "
        f"on map preset '{preset_name}' ({map_w}×{map_h}).",
        "",
        "Required rules (no fallbacks):",
        "  • Route >50% of combined segment length on streets or water crossings",
        "  • Follow OSM street polylines (no straight chords or grid shortcuts)",
        f"  • Line endpoints within {AI_POPULATION_ANCHOR_RADIUS_GRID:g} grid unit(s) of scored population anchors",
        "",
        "Environment:",
        f"  • OSM street spatial index loaded: {'yes' if street_data else 'NO'} "
        f"({index_cells} index cells, {roads_in_bounds} roads in map bounds)",
    ]
    lines.extend(f"  • {name} present: {present}" for name, present in road_files)
    if not street_data:
        lines.extend(road_fix_hint)
    lines.extend([
        "",
        f"Turn context: spendable cash ${money:,}; {existing} existing line route(s) on map.",
    ])
    if trace:
        lines.append("")
        lines.append("Attempt trace this turn:")
        for item in trace[:12]:
            lines.append(f"  • {item}")
        if len(trace) > 12:
            lines.append(f"  • … and {len(trace) - 12} more")
    else:
        lines.extend([
            "",
            "No pair-level trace was recorded; likely causes:",
            "  • No population anchor pair produced a street polyline passing build rules",
            "  • Cached preset road segments were empty or overlapped existing lines",
            "  • Turn time budget expired before a compliant corridor was found",
        ])
    return "\n".join(lines)


def _ai_player_lacks_street_served_line(ops, player) -> bool:
    if player.get_line_names():
        return False
    if not hasattr(ops, 'get_build_queue'):
        return True
    for job in ops.get_build_queue() or []:
        if job.get('player') == player and job.get('type') in ('line', 'line_extension'):
            return False
    return True


def _ai_street_compliance_would_fail(
    ops, player, game_map, preset, results,
) -> bool:
    """True when an OSM map AI finished the turn without a compliant line build."""
    if not getattr(player, 'is_ai', False):
        return False
    if ops and hasattr(ops, 'is_player_eliminated') and ops.is_player_eliminated(player):
        return False
    if not _preset_requires_street_polylines(game_map, preset):
        return False
    if not _ai_player_lacks_street_served_line(ops, player):
        return False
    if results and any(a == 'create_line' for a, _ in results):
        return False
    return True


def _ai_try_ensure_street_spatial_index_loaded(game_map, preset_name: str) -> bool:
    """Force-load or rebuild the OSM road spatial index. Returns True when index has cells."""
    preset_name = preset_name or getattr(game_map, 'map_preset_name', None) or ''
    if not preset_name or game_map is None:
        return False
    try:
        from map_preset_loader import preset_has_road_support, preload_road_data_for_preset
        if not preset_has_road_support(preset_name):
            return False
    except Exception:
        return False
    if _ai_osm_street_routing_data_available(game_map, preset_name):
        return True
    try:
        from map_preset_loader import get_preset_road_utils
        road_utils = get_preset_road_utils(preset_name)
        road_utils._ROAD_SPATIAL_INDEX = None
        road_utils._BRIDGE_SPATIAL_INDEX = None
        road_utils._SPATIAL_INDEX_BOUNDS_SIG = None
    except Exception:
        pass
    try:
        preload_road_data_for_preset(preset_name, game_map)
    except Exception:
        pass
    return _ai_osm_street_routing_data_available(game_map, preset_name)


def _ai_handle_street_compliance_at_turn_end(
    ops,
    player,
    game_map,
    current_year,
    preset,
    results,
    *,
    first_calendar_year: bool,
    ai_join_first_line_pending: bool,
    progress_callback=None,
    deadline_sec=None,
    street_index_retry: bool,
):
    """Retry once after loading spatial index; raise in debug mode if still non-compliant."""
    if not _ai_street_compliance_would_fail(ops, player, game_map, preset, results):
        validate_ai_turn_results(ops, player, results)
        return results
    preset_name = getattr(game_map, 'map_preset_name', None) or ''

    def _retry_turn_after_index_load(note: str):
        _ai_note_street_compliance_issue(ops, player, note)
        return run_ai_turn(
            ops, player,
            progress_callback=progress_callback,
            deadline_sec=deadline_sec,
            _street_index_retry=True,
        )

    if not street_index_retry:
        try:
            if _ai_try_ensure_street_spatial_index_loaded(game_map, preset_name):
                return _retry_turn_after_index_load(
                    "OSM street spatial index loaded; retrying AI turn once.",
                )
        except Exception:
            pass
    try:
        _ai_maybe_raise_street_compliance_error(
            ops, player, game_map, current_year, preset, results,
            first_calendar_year=first_calendar_year,
            ai_join_first_line_pending=ai_join_first_line_pending,
        )
    except AIStreetComplianceError:
        if not street_index_retry:
            try:
                if _ai_try_ensure_street_spatial_index_loaded(game_map, preset_name):
                    return _retry_turn_after_index_load(
                        "OSM street spatial index loaded after compliance error; "
                        "retrying AI turn once.",
                    )
            except Exception:
                pass
        raise
    validate_ai_turn_results(ops, player, results)
    return results


def _ai_maybe_raise_street_compliance_error(
    ops,
    player,
    game_map,
    current_year,
    preset,
    results,
    *,
    first_calendar_year: bool,
    ai_join_first_line_pending: bool,
) -> None:
    """In debug mode, fail loudly when an OSM map AI cannot build a compliant line."""
    del first_calendar_year, ai_join_first_line_pending  # reserved for future opener-specific hints
    if not _ai_debug_notifications_enabled(ops):
        return
    if not _ai_street_compliance_would_fail(ops, player, game_map, preset, results):
        return
    msg = _build_street_compliance_error_message(ops, player, game_map, current_year, preset=preset)
    _record_street_build_failure(ops, player, game_map, current_year, preset=preset)
    raise AIStreetComplianceError(msg)


def _record_street_build_failure(ops, player, game_map, current_year, preset=None) -> None:
    if ops is None:
        return
    msg = _format_street_route_failure_message(ops, player, game_map, current_year, preset=preset)
    pname = player.get_name() if hasattr(player, 'get_name') else getattr(player, 'name', 'AI')
    entry = (pname, msg)
    failures = getattr(ops, '_ai_street_build_failures', None)
    if failures is None:
        ops._ai_street_build_failures = []
        failures = ops._ai_street_build_failures
    if entry not in failures:
        failures.append(entry)


def _ai_debug_notifications_enabled(ops) -> bool:
    game = getattr(ops, 'game', None) if ops is not None else None
    if game is None:
        return True
    return bool(getattr(game, 'ai_debug_notifications_enabled', True))


def _record_ai_debug_issue(ops, player, message: str) -> None:
    if ops is None or not _ai_debug_notifications_enabled(ops):
        return
    pname = player.get_name() if hasattr(player, 'get_name') else getattr(player, 'name', 'AI')
    entry = (pname, message)
    issues = getattr(ops, '_ai_debug_issues', None)
    if issues is None:
        ops._ai_debug_issues = []
        issues = ops._ai_debug_issues
    if entry not in issues:
        issues.append(entry)


def _ai_starting_money_reference(ops) -> int:
    game = getattr(ops, 'game', None) if ops is not None else None
    if game is not None:
        ref = getattr(game, 'starting_money', None)
        if ref is not None:
            return int(ref)
    return int(STARTING_MONEY)


def _ai_surplus_cash_should_expand(ops, player, money: int, sustained_profit_phase: bool) -> bool:
    if money <= _ai_starting_money_reference(ops):
        return False
    if player.get_line_names():
        return True
    q = ops.get_build_queue() if hasattr(ops, 'get_build_queue') else []
    return any(
        b.get('player') == player and b.get('type') in ('line', 'line_extension')
        for b in (q or [])
    )


def _ai_turn_time_exceeded(ops) -> bool:
    deadline = getattr(ops, '_ai_turn_deadline_mono', None) if ops is not None else None
    if not isinstance(deadline, (int, float)) or isinstance(deadline, bool):
        return False
    return ai_clock.now() >= float(deadline)


def _ai_turn_time_remaining(ops) -> float:
    """Clock seconds left (see AI_CLOCK_REAL_SECONDS)."""
    deadline = getattr(ops, '_ai_turn_deadline_mono', None) if ops is not None else None
    if not isinstance(deadline, (int, float)) or isinstance(deadline, bool):
        return float('inf')
    return max(0.0, float(deadline) - ai_clock.now()) / AI_CLOCK_REAL_SECONDS


def _ai_turn_time_low(ops, threshold_sec: float = 20.0) -> bool:
    """True when less than threshold_sec remains on the AI turn clock."""
    return _ai_turn_time_remaining(ops) < float(threshold_sec)


_AI_ROAD_SEGMENT_MAX_POINTS_DEFAULT = 24
_AI_ROAD_SEGMENT_MAX_POINTS_OPENER = 16


def _ai_osm_line_build_prefer_speed(
    ops, existing_routes, first_game_year: bool, is_first: bool,
) -> bool:
    """Take the first viable OSM corridor instead of scoring many retries."""
    if first_game_year and is_first:
        return True
    if existing_routes:
        return True
    if _ai_turn_time_remaining(ops) < 55.0:
        return True
    return False


def _ai_should_defer_lobby_marketplace(
    years_from_start: int,
    has_revenue_line: bool,
    has_profitable_line: bool,
    lines_with_two_stations: bool,
) -> bool:
    """Defer lobbying and marketplace until the network earns revenue."""
    if has_revenue_line:
        return False
    if years_from_start <= 6:
        return True
    if years_from_start <= 14 and not (has_profitable_line and lines_with_two_stations):
        return True
    return False


def _ai_append_existing_route_cache(ops, route_points) -> None:
    """Extend per-turn overlap cache after a line create/extend instead of full rebuild."""
    if ops is None or not route_points or len(route_points) < 2:
        return
    cached = getattr(ops, '_ai_existing_routes_cache', None)
    if isinstance(cached, list):
        cached.append(list(route_points))
    else:
        ops._ai_existing_routes_cache = None


def _ai_begin_line_build_turn(ops) -> None:
    """Reset per-turn caches/counters so line creation does not repeat expensive OSM pulls."""
    if ops is None:
        return
    ops._ai_road_segment_pull_cache = {}
    ops._ai_osm_full_build_calls = 0
    ops._ai_first_year_opener_attempted = False
    ops._ai_existing_routes_cache = None
    ops._ai_route_time_given = 0
    # This turn's searches (see _ai_search_enough): good builds found, misses, rejected targets.
    ops._ai_turn_search = {'found': 0, 'failed_lines': 0, 'failed_extend': {}, 'rejected_targets': set()}


def _ai_turn_search(ops):
    """This turn's search tally, or None outside an AI turn (no limits then)."""
    return getattr(ops, '_ai_turn_search', None) if ops is not None else None


def _ai_search_needs_line(ops, player) -> bool:
    """A company with no line (built or queued) always keeps looking for one."""
    try:
        if player.get_line_names():
            return False
        return not any(b.get('player') is player and b.get('type') in ('line', 'line_extension')
                       for b in (ops.get_build_queue() or []))
    except Exception:
        return False


def _ai_search_enough(ops, player) -> bool:
    """True once this turn's searches found enough good lines and extensions (the base number
    plus the extra lines a cash-rich company may open): the AI stops searching instead of
    running until its time is out."""
    tally = _ai_turn_search(ops)
    if tally is None or _ai_search_needs_line(ops, player):
        return False
    from game_presets import AI_SEARCH_ENOUGH_GOOD_BUILDS
    try:
        extra = int(_ai_cash_expansion_lines(ops, player))
    except Exception:
        extra = 0
    return tally['found'] >= AI_SEARCH_ENOUGH_GOOD_BUILDS + max(0, extra)


def _ai_mark_first_year_opener_attempted(ops) -> None:
    if ops is not None:
        ops._ai_first_year_opener_attempted = True


def _ai_opener_overlap_routes(
    existing_routes,
    *,
    first_calendar_year: bool,
    ai_join_first_line_pending: bool,
):
    """Year-1 / join-year openers ignore same-turn queued geometry so every AI can build."""
    if first_calendar_year or ai_join_first_line_pending:
        return None
    return existing_routes


def _ai_line_cost_factor(is_bus_or_ferry: bool) -> float:
    """game_presets.line_construction_cost_factor at the game's price level, for this module's
    rough prices per grid unit (they were set when that level was 2)."""
    from game_presets import BASE_CONSTRUCTION_COST_FACTOR, CONSTRUCTION_COST_MULTIPLIER
    return line_construction_cost_factor(is_bus_or_ferry) * BASE_CONSTRUCTION_COST_FACTOR * CONSTRUCTION_COST_MULTIPLIER / 2.0


def _ai_osm_build_budget_exhausted(ops, *, first_opener: bool = False) -> bool:
    if ops is None:
        return False
    if _ai_turn_time_low(ops, 10.0):
        return True
    n = int(getattr(ops, '_ai_osm_full_build_calls', 0) or 0)
    cap = 4 if first_opener else 2
    if _ai_turn_time_low(ops, 20.0):
        cap = min(cap, 2 if first_opener else 1)
    # Cash-rich companies may try more lines this turn (see _ai_cash_expansion_lines).
    cap += int(getattr(ops, '_ai_osm_build_cap_bonus', 0) or 0)
    return n >= cap


def _ai_record_osm_build_call(ops) -> None:
    if ops is not None:
        ops._ai_osm_full_build_calls = int(getattr(ops, '_ai_osm_full_build_calls', 0) or 0) + 1


def validate_ai_turn_results(ops, player, results):
    """Raise AIIdleTurnError if a living AI has an empty action list. Call after run_ai_turn from orchestrators."""
    if not getattr(player, 'is_ai', False):
        return
    if not ops or not hasattr(ops, 'is_player_eliminated') or ops.is_player_eliminated(player):
        return
    # Empty turns are allowed: UI lists "No actions" instead of synthetic bookkeeping.


def _ai_has_meaningful_year_progress(ops, player, acts: list) -> bool:
    """True when the AI may mark its calendar-year turn complete."""
    if acts:
        return True
    if getattr(player, 'get_line_names', None) and player.get_line_names():
        return True
    if hasattr(ops, 'get_build_queue'):
        for job in ops.get_build_queue() or []:
            if job.get('player') == player:
                return True
    # No actions and no queued work: still complete the year (shown as idle in AI Watch).
    return True


def run_pending_ai_in_year_turns(
    ops,
    progress_callback=None,
    players=None,
    deadline_sec=None,
    on_player_completed=None,
):
    """Run run_ai_turn for each AI that has not completed actions this calendar year.

    Returns (ai_results_list, ai_build_failures) where ai_results_list is [(player, acts), ...].
    Each AI is marked complete once its turn finishes so End Year can proceed after action counts
    are known (failures are still reported in ai_build_failures).
    on_player_completed: optional callable(player) after an in-year turn finishes.
    """
    import gc
    # (what is there already is left out of the search for unreachable objects after each turn: going
    # over all the game's data took half a second each time)
    collecting = gc.isenabled()
    gc.disable()
    gc.freeze()
    try:
        return _run_pending_ai_in_year_turns(ops, progress_callback, players, deadline_sec, on_player_completed)
    finally:
        if ops is not None:
            ops.__dict__.pop('_ai_train_sums', None)
        gc.unfreeze()
        if collecting:
            gc.enable()


def _run_pending_ai_in_year_turns(ops, progress_callback, players, deadline_sec, on_player_completed):
    import gc
    pending = list(players) if players is not None else ops.get_ai_players_needing_in_year_turn()
    ai_results_list = []
    ai_build_failures = []
    if ops is not None:
        ops._ai_street_build_failures = []
        ops._ai_debug_issues = []
    for player in pending:
        if ops.ai_in_year_turn_completed(player):
            continue
        acts = []
        try:
            acts = run_ai_turn(
                ops, player, progress_callback=progress_callback, deadline_sec=deadline_sec
            )
            validate_ai_turn_results(ops, player, acts)
            if not _ai_has_meaningful_year_progress(ops, player, acts):
                raise AIIdleTurnError(
                    f"Living AI {player.get_name()!r} took no meaningful actions (year {ops.get_year()})."
                )
            ai_results_list.append((player, acts))
        except AIIdleTurnError as e:
            ai_results_list.append((player, acts or []))
            ai_build_failures.append((player.get_name(), str(e)))
        except Exception as e:
            ai_results_list.append((player, acts or []))
            ai_build_failures.append((player.get_name(), str(e)))
        finally:
            player._ai_in_year_action_count = len(acts or [])
            ops.mark_ai_in_year_turn_completed(player)
            gc.collect()
            gc.freeze()
            if on_player_completed is not None:
                try:
                    on_player_completed(player)
                except Exception:
                    pass
    if ops is not None:
        ai_build_failures.extend(getattr(ops, '_ai_street_build_failures', []))
        ai_build_failures.extend(getattr(ops, '_ai_debug_issues', []))
    return ai_results_list, ai_build_failures


# AI actions are limited only by the turn time budget (see AI_TURN_TIME_BUDGET_SEC).
_WEALTHY_MONEY_THRESHOLD = 60_000
_AI_BANKRUPTCY_RUNWAY_YEARS = 5


def _ai_years_until_cash_exhausted(money: float, estimated_costs_next: float, net_income: float) -> float:
    """Rough calendar years until cash hits zero at the current burn rate."""
    if money <= 0:
        return 0.0
    if net_income < 0:
        burn = abs(float(net_income))
        return money / burn if burn > 0 else float('inf')
    drain = float(estimated_costs_next) - float(net_income)
    if drain <= 0:
        return float('inf')
    return money / drain


def _ai_runway_years(
    money: float, estimated_costs_next: float, net_income: float, line_profit: float,
) -> float:
    """Cash runway in years, factoring line profit when overhead makes net negative."""
    if money <= 0:
        return 0.0
    if net_income > 0:
        return _ai_years_until_cash_exhausted(money, estimated_costs_next, net_income)
    if line_profit > 0:
        cost_burn = float(estimated_costs_next) - float(line_profit)
        if cost_burn <= 0:
            return float('inf')
        return money / cost_burn
    return _ai_years_until_cash_exhausted(money, estimated_costs_next, net_income)


def _ai_near_term_bankruptcy_risk(
    money: float, estimated_costs_next: float, net_income: float, about_to_go_bankrupt: bool,
    *, line_profit: float = 0.0,
) -> bool:
    """True when bankruptcy is imminent (next year) or cash runway is within five calendar years."""
    if about_to_go_bankrupt:
        return True
    runway = _ai_runway_years(money, estimated_costs_next, net_income, line_profit)
    return runway <= _AI_BANKRUPTCY_RUNWAY_YEARS


def _ai_extension_needs_profit_proof(
    near_term_bankruptcy_risk: bool, *, net_income: float, line_profit: float, has_profitable_line: bool,
) -> bool:
    """When True, extensions must pass conservative profit/payback checks."""
    if not near_term_bankruptcy_risk:
        return False
    if has_profitable_line and (net_income > 0 or line_profit > 0):
        return False
    return True

# Map-agnostic section grid for first-line spread: any map is divided into 36 sections (6x6).
# Used so multiple AIs prefer building first line in different sections (works for any preset).
AI_MAP_SECTION_COLS = 6
AI_MAP_SECTION_ROWS = 6


def _game_start_year(ops) -> int:
    if ops is None:
        return 1830
    try:
        tl = ops.get_game().get_timeline()
        y = getattr(tl, 'initial_year', None)
        if isinstance(y, (int, float)) and not isinstance(y, bool):
            return int(y)
    except Exception:
        pass
    return 1830


def _timeline_year_span(ops) -> tuple:
    """Return (initial_year, end_year) for fare scaling; end is at least initial+1."""
    if ops is None:
        return (1830, 2050)
    try:
        tl = ops.get_game().get_timeline()
        sy = int(getattr(tl, 'initial_year', None) or 1830)
        ey = int(getattr(tl, 'end_year', None) or 2050)
        return (sy, max(sy + 1, ey))
    except Exception:
        return (1830, 2050)


def _inflate_econ(ops, year: int, base_amount: float, max_factor: float = 10.0) -> int:
    """Scale a base-year dollar threshold to nominal currency for ``year``."""
    if ops is not None:
        fn = getattr(ops, 'inflate_economic_value', None)
        if callable(fn):
            try:
                raw = fn(base_amount, max_factor=max_factor)
                if isinstance(raw, (int, float)) and not isinstance(raw, bool):
                    return int(raw)
            except Exception:
                pass
    from inflation_utils import inflate_economic_value
    try:
        year_i = int(year)
    except (TypeError, ValueError):
        year_i = 1830
    sy, ey = _timeline_year_span(ops)
    return inflate_economic_value(
        base_amount, year_i, start_year=sy, end_year=ey, max_factor=max_factor,
    )


def _ai_budget_bounds(ops, year: int, amount, *, floor: float = 500, ceiling: float = 120000) -> int:
    """Clamp a spend/budget amount to inflation-scaled floor and ceiling."""
    lo = _inflate_econ(ops, year, floor)
    hi = _inflate_econ(ops, year, ceiling)
    return min(max(lo, int(amount)), hi)


def _years_from_game_start(ops, current_year: int) -> int:
    return max(0, int(current_year) - _game_start_year(ops))


def ai_finance_year_requires_sustained_profit(ops, finance_year: int) -> bool:
    """True when this settled calendar year's net must be positive (post-bootstrap win criterion)."""
    return _years_from_game_start(ops, finance_year) > AI_BOOTSTRAP_TURNS


def record_ai_settled_annual_net(ops, player, finance_year: int, net: float) -> None:
    """Store year-end net from ``advance_year_complete`` for profitability checks and AI heuristics."""
    hist = getattr(player, '_ai_annual_net_by_year', None)
    if hist is None:
        hist = {}
        player._ai_annual_net_by_year = hist
    hist[int(finance_year)] = float(net)


def ai_last_settled_annual_net(player, before_year: int) -> Optional[float]:
    """Net from the most recent settled year strictly before ``before_year``, if recorded."""
    hist = getattr(player, '_ai_annual_net_by_year', None) or {}
    prior = [y for y in hist if int(y) < int(before_year)]
    if not prior:
        return None
    return float(hist[max(prior)])


def ai_count_post_bootstrap_negative_years(ops, player) -> int:
    hist = getattr(player, '_ai_annual_net_by_year', None) or {}
    return sum(
        1 for y, net in hist.items()
        if ai_finance_year_requires_sustained_profit(ops, y) and float(net) <= 0
    )


def ai_has_post_bootstrap_profit_win(ops, player) -> bool:
    """True once any post-bootstrap settled year had net > 0."""
    hist = getattr(player, '_ai_annual_net_by_year', None) or {}
    return any(
        ai_finance_year_requires_sustained_profit(ops, y) and float(net) > 0
        for y, net in hist.items()
    )


def get_idle_human_benchmark_player(ops, ai_player) -> Optional[object]:
    """Non-AI human in the same game (the do-nothing comparison player), if any."""
    if not ops:
        return None
    for p in ops.get_players():
        if p is ai_player:
            continue
        if getattr(p, 'is_ai', False):
            continue
        if getattr(p, 'is_public_ta', False):
            continue
        return p
    return None


def is_idle_human_benchmark_game(ops, ai_player) -> bool:
    """True only when comparing AI survival to a do-nothing human (not normal multiplayer)."""
    if not ops:
        return False
    game = getattr(ops, 'game', None)
    if game is not None and getattr(game, 'idle_human_benchmark_enabled', False) is True:
        return True
    from game_presets import AI_OUTLAST_IDLE_STARTING_MONEY
    game_start = getattr(game, 'starting_money', None) if game is not None else None
    if game_start is None or not isinstance(game_start, (int, float)) or isinstance(game_start, bool):
        return False
    if int(game_start) != int(AI_OUTLAST_IDLE_STARTING_MONEY):
        return False
    idle = get_idle_human_benchmark_player(ops, ai_player)
    if not idle:
        return False
    try:
        if idle.get_line_names():
            return False
    except Exception:
        pass
    return True


def record_player_money_at_year_end(player, finance_year: int, money: int) -> None:
    hist = getattr(player, '_player_money_at_year_end', None)
    if hist is None:
        hist = {}
        player._player_money_at_year_end = hist
    hist[int(finance_year)] = int(money)


def player_last_solvent_calendar_year(ops, player) -> int:
    """Last calendar year the player had money > 0 at year-end (or current year if still solvent)."""
    start = _game_start_year(ops)
    last = start
    hist = getattr(player, '_player_money_at_year_end', None) or {}
    for y, m in hist.items():
        if float(m) > 0:
            last = max(last, int(y))
    if ops and not ops.is_player_eliminated(player) and ops.get_player_money(player) > 0:
        last = max(last, int(ops.get_year()))
    return last


def player_survival_years(ops, player) -> int:
    """Years from timeline start through last solvent calendar year."""
    return max(0, player_last_solvent_calendar_year(ops, player) - _game_start_year(ops))


def ai_outlasts_idle_player(ops, ai_player, idle_player) -> bool:
    """True when the AI's solvent span exceeds the idle human's (survives longer)."""
    if idle_player is None:
        return True
    return player_survival_years(ops, ai_player) > player_survival_years(ops, idle_player)


def ai_profitability_onset_in_window(ops, player) -> bool:
    """True if the first settled year with positive net falls within turns [ONSET_MIN, ONSET_MAX]."""
    from game_presets import AI_PROFITABILITY_ONSET_MAX_TURN, AI_PROFITABILITY_ONSET_MIN_TURN

    hist = getattr(player, '_ai_annual_net_by_year', None) or {}
    start = _game_start_year(ops)
    first_pos_year = None
    for y in sorted(int(y) for y in hist.keys()):
        if float(hist[y]) > 0:
            first_pos_year = int(y)
            break
    if first_pos_year is None:
        return False
    turn = first_pos_year - start
    return AI_PROFITABILITY_ONSET_MIN_TURN <= turn <= AI_PROFITABILITY_ONSET_MAX_TURN


def ai_profitability_sustain_window_start_year(ops) -> int:
    """First calendar year counted for the post-onset sustained-profit check (after turns 5–15 window)."""
    from game_presets import AI_PROFITABILITY_ONSET_MAX_TURN

    return _game_start_year(ops) + int(AI_PROFITABILITY_ONSET_MAX_TURN) + 1


def ai_profitability_sustained_mostly_through_year(
    ops,
    player,
    *,
    through_calendar_year: int = None,
    min_fraction: float = None,
) -> bool:
    """True if most settled years from post-onset (turn 16+) through ``through_calendar_year`` have net > 0."""
    from game_presets import AI_PROFITABILITY_SUSTAIN_MIN_FRACTION, AI_PROFITABILITY_SUSTAIN_THROUGH_CALENDAR_YEAR

    if through_calendar_year is None:
        through_calendar_year = AI_PROFITABILITY_SUSTAIN_THROUGH_CALENDAR_YEAR
    if min_fraction is None:
        min_fraction = AI_PROFITABILITY_SUSTAIN_MIN_FRACTION
    hist = getattr(player, '_ai_annual_net_by_year', None) or {}
    sustain_from = ai_profitability_sustain_window_start_year(ops)
    end_y = int(through_calendar_year)
    window = sorted(int(y) for y in hist.keys() if sustain_from <= int(y) <= end_y)
    if not window:
        return False
    positive = sum(1 for y in window if float(hist[y]) > 0)
    need = max(1, int(math.ceil(len(window) * float(min_fraction))))
    return positive >= need


def ai_profitability_profile_met(ops, player) -> bool:
    """Onset in turns 5–15 and mostly positive nets through calendar year 1900."""
    return ai_profitability_onset_in_window(ops, player) and ai_profitability_sustained_mostly_through_year(
        ops, player
    )


def ai_capital_spending_allowed_vs_idle(ops, player, spendable: int = 0) -> bool:
    """False when the AI is behind a do-nothing human's cash and should not queue more capital spend."""
    if not is_idle_human_benchmark_game(ops, player):
        return True
    idle = get_idle_human_benchmark_player(ops, player)
    if not idle or ops.is_player_eliminated(idle):
        return True
    ai_money = ops.get_player_money(player)
    idle_money = ops.get_player_money(idle)
    if ai_money >= idle_money:
        return True
    if not player.get_line_names():
        # (Also with lines being built: a new company opens several at once.)
        year = ops.get_year() if ops else 1830
        return (
            spendable >= _inflate_econ(ops, year, 2500)
            and ai_money > _inflate_econ(ops, year, 12000)
        )
    if player.get_line_names():
        year = ops.get_year() if ops else 1830
        return spendable >= _inflate_econ(ops, year, 1200)
    return False


def _is_first_game_year(ops, current_year: int) -> bool:
    return int(current_year) == _game_start_year(ops)


def _ai_join_year_pending_first_line(ops, player, current_year: int) -> bool:
    """True when this AI joined in ``current_year`` and still has no line and no line/extension in the build queue."""
    jy = getattr(player, '_ai_join_game_year', None)
    if jy is None or int(current_year) != int(jy):
        return False
    if not getattr(player, 'is_ai', False):
        return False
    try:
        names = player.get_line_names()
    except Exception:
        names = []
    if names:
        return False
    q = ops.get_build_queue() if ops and hasattr(ops, 'get_build_queue') else []
    if not isinstance(q, list):
        q = []
    return not any(
        b.get('player') == player and b.get('type') in ('line', 'line_extension') for b in q
    )


def _normalize_ai_focus(focus) -> str:
    if focus in (None, 'random', 'Random'):
        return AI_DEFAULT_FOCUS
    return focus if focus in AI_FOCUSES else AI_DEFAULT_FOCUS


def point_to_section(game_map, x: float, y: float) -> tuple:
    """Return (col, row) section index for a point. Works for any map using width/height.
    Section indices are in [0, AI_MAP_SECTION_COLS-1] and [0, AI_MAP_SECTION_ROWS-1]."""
    w_raw = getattr(game_map, 'width', 1)
    h_raw = getattr(game_map, 'height', 1)
    w = max(1, int(w_raw)) if isinstance(w_raw, (int, float)) and not isinstance(w_raw, bool) else 1
    h = max(1, int(h_raw)) if isinstance(h_raw, (int, float)) and not isinstance(h_raw, bool) else 1
    cx = min(AI_MAP_SECTION_COLS - 1, max(0, int(AI_MAP_SECTION_COLS * float(x) / w)))
    cy = min(AI_MAP_SECTION_ROWS - 1, max(0, int(AI_MAP_SECTION_ROWS * float(y) / h)))
    return (cx, cy)


def get_used_sections_for_first_line(ops, game_map, existing_routes: list = None) -> set:
    """Return set of (col, row) sections already used by existing lines or build queue.
    Used so AI prefers building first line in an unused section (any map).
    existing_routes: optional pre-fetched list from run_ai_turn (avoids redundant work)."""
    used = set()
    routes = existing_routes if existing_routes is not None else _get_existing_line_routes_for_overlap(ops, game_map)
    for route in routes:
        if len(route) < 2:
            continue
        pts = [(float(p[0]), float(p[1])) for p in route]
        cx_avg = sum(p[0] for p in pts) / len(pts)
        cy_avg = sum(p[1] for p in pts) / len(pts)
        used.add(point_to_section(game_map, cx_avg, cy_avg))
    return used


def _ai_line_create_result_ok(result) -> bool:
    """True if create_line_complete / _try_build_line returned a queued build (not an explicit failure dict)."""
    if result is None:
        return False
    if isinstance(result, dict) and result.get("success") is False:
        return False
    return True


def get_preferred_section_for_player(player, game_map, ops=None) -> tuple:
    """Return (col, row) section index this AI should prefer for its first line.
    Varies by game (game_seed) so each play-through AIs spread differently and don't make the same choices."""
    pid = getattr(player, 'player_id', 0)
    game_seed = _get_game_seed(ops) if ops is not None else 0
    col = (pid + (game_seed % 1000)) % AI_MAP_SECTION_COLS
    row = ((pid * 7 + (game_seed // 1000)) // AI_MAP_SECTION_COLS) % AI_MAP_SECTION_ROWS
    return (col, row)


# Line specialty (ai_specialties) the AI whose turn is running builds this turn; None outside turns.
_AI_TURN_SPECIALTY: Optional[str] = None
# Share of a new line's length that may run alongside existing lines this turn (None: the
# usual AI_ROUTE_MAX_SHARED_SHARE). Raised for a company playing to win after turns in which it
# found nowhere to build (see _ai_overlap_share_for).
_AI_TURN_OVERLAP_SHARE: Optional[float] = None


def _ai_line_jobs(ops, player) -> int:
    """The company's lines plus its new lines in the build queue."""
    try:
        queued = sum(1 for b in (ops.get_build_queue() or [])
                     if b.get('player') is player and b.get('type') == 'line')
    except Exception:
        queued = 0
    return len(player.get_line_names() or []) + queued


def _ai_overlap_share_for(player) -> Optional[float]:
    """This turn's overlap allowance: the usual share, plus AI_DRY_TURN_OVERLAP_STEP for each
    turn in a row a company playing to win ended with idle cash and no new line (up to 1: any
    route)."""
    if not ai_plays_to_win(player):
        return None
    from game_presets import AI_ROUTE_MAX_SHARED_SHARE, AI_DRY_TURN_OVERLAP_STEP
    dry = int(getattr(player, '_ai_dry_turns', 0) or 0)
    return min(1.0, float(AI_ROUTE_MAX_SHARED_SHARE) + float(AI_DRY_TURN_OVERLAP_STEP) * dry)
# Map of the AI turn in progress (its scale turns the specialties' distances in miles into grid units).
_AI_TURN_MAP = None


def _ai_turn_specialty() -> Optional[str]:
    return _AI_TURN_SPECIALTY


def _ai_turn_build_mode(ops, current_year=None) -> Optional[str]:
    """'rail', 'bus' or 'ferry' for lines built this turn (None: no specialty, old behaviour)."""
    spec = _AI_TURN_SPECIALTY
    if spec is None:
        return None
    from ai_specialties import build_mode
    try:
        buses = bool(ops.bus_lines_available(current_year)) if ops is not None else False
    except Exception:
        buses = False
    return build_mode(spec, buses)


def _ai_turn_length_bounds(game_map, current_year: int) -> tuple:
    """(shortest, longest) line, in grid units, of the kind built this turn (None: no limit)."""
    from ai_specialties import horse_bus_length_bounds, route_length_bounds
    coach = horse_bus_length_bounds(_AI_TURN_SPECIALTY, current_year, game_map)
    return coach if coach[1] is not None else route_length_bounds(_AI_TURN_SPECIALTY, game_map)


def _ai_coach_places_share(game_map, current_year: int, min_pop: int) -> Optional[float]:
    """Share of the places with ``min_pop`` people that horse-drawn bus lines join (the
    AI_HORSE_BUS_PLACES most populated ones); None for other lines and later years."""
    from ai_specialties import horse_bus_length_bounds
    from game_presets import AI_HORSE_BUS_PLACES
    if horse_bus_length_bounds(_AI_TURN_SPECIALTY, current_year, game_map)[1] is None:
        return None
    return min(1.0, (AI_HORSE_BUS_PLACES + 0.5) / max(1, len(_ai_qualifying_population_cells(game_map, min_pop))))


def _ai_open_with_a_paying_line(ops, player, game_map, build) -> Optional[dict]:
    """A company's first line: one expected to pay (_AI_OPENER_MUST_PAY), of its own kinds or, when none of
    those would, in-city rail. ``build()`` searches for a line of this turn's kind. When nothing would pay:
    the best railway there is, as its riders grow the most (a ferry's terminals alone sink a company, and
    one bus carries nobody)."""
    global _AI_OPENER_MUST_PAY, _AI_TURN_SPECIALTY
    from ai_specialties import CITY_RAIL, PROFILES, _game_preset_name, map_allowed_specialties, specialties_of
    from game_presets import AI_PAYING_OPENER_SECONDS
    kept, own = _AI_TURN_SPECIALTY, specialties_of(player)
    year = int(ops.get_year())
    if kept is None:
        return build()
    city = [CITY_RAIL] if CITY_RAIL in map_allowed_specialties(_game_preset_name(ops.get_game())) else []
    kinds = [kept] + [kind for kind in own if kind != kept]
    kinds += [kind for kind in city if kind not in kinds]
    if getattr(player, '_ai_paying_opener_year', None) == year:   # (one search a year)
        kinds = []
    player._ai_paying_opener_year = year
    _AI_OPENER_MUST_PAY = True
    try:
        for kind in kinds:
            _AI_TURN_SPECIALTY = kind
            least = ai_clock.now() + AI_PAYING_OPENER_SECONDS * AI_CLOCK_REAL_SECONDS
            ops._ai_turn_deadline_mono = max(float(getattr(ops, '_ai_turn_deadline_mono', None) or 0), least)
            line = build()
            if _ai_line_create_result_ok(line):
                return line
        _AI_OPENER_MUST_PAY = False
        rail = (PROFILES.get(kept) or {}).get('mode') == 'rail'
        for kind in dict.fromkeys([kept] if rail or not city else city + [kept]):
            _AI_TURN_SPECIALTY = kind
            line = build()
            if _ai_line_create_result_ok(line):
                return line
        return None
    finally:
        _AI_OPENER_MUST_PAY, _AI_TURN_SPECIALTY = False, kept


def _ai_turn_allows_ferry_lines(ops, player) -> bool:
    """Ferry lines may be built by ferry companies, and by others once they are profitable."""
    if _AI_TURN_SPECIALTY is None:
        return True
    from ai_specialties import FERRY, allowed_specialties
    return FERRY in allowed_specialties(ops, player)


def _ai_cash_expansion_lines(ops, player) -> int:
    """Extra lines a company should try to open this turn because it has idle cash: one per
    AI_CASH_EXPANSION_MONEY_PER_LINE above AI_CASH_EXPANSION_RESERVE (both inflated), up to
    AI_CASH_EXPANSION_MAX_LINES_PER_TURN."""
    from game_presets import (
        AI_CASH_EXPANSION_MAX_LINES_PER_TURN, AI_CASH_EXPANSION_MONEY_PER_LINE, AI_CASH_EXPANSION_RESERVE,
        AI_EARLY_EXPANSION_MONEY_PER_LINE, AI_EARLY_EXPANSION_RESERVE,
    )
    if not getattr(player, 'is_ai', False) or ops is None:
        return 0
    # (In its first years a company puts nearly all its money into lines.)
    try:
        # (and so does an older one whose lines all lose money: a better one is what saves it)
        early = _ai_early_years(ops, player) or _ai_all_lines_lose(ops, player)
        money = int(ops.get_player_money(player))
        reserve = int(ops.inflate_economic_value(
            AI_EARLY_EXPANSION_RESERVE if early else AI_CASH_EXPANSION_RESERVE, max_factor=10.0))
        per_line = max(1, int(ops.inflate_economic_value(
            AI_EARLY_EXPANSION_MONEY_PER_LINE if early else AI_CASH_EXPANSION_MONEY_PER_LINE, max_factor=10.0)))
        if early:
            from game_presets import AI_EARLY_LOSS_YEARS_HELD
            reserve += max(int(ops.inflate_economic_value(_ai_early_money_held(ops, player), max_factor=10.0)),
                           int(-float(getattr(player, 'last_year_net', 0) or 0) * AI_EARLY_LOSS_YEARS_HELD / 2))
    except Exception:
        return 0
    surplus = money - reserve
    if surplus <= 0:
        return 0
    return int(min(AI_CASH_EXPANSION_MAX_LINES_PER_TURN, surplus // per_line))


def _ai_early_money_held(ops, player) -> int:
    """Money (1830 prices) a new company keeps for the lines it has, or is building, that do not
    cover their own costs yet, and for the one it would build next."""
    from game_presets import AI_EARLY_HOLD_LOSS_YEARS, AI_EARLY_HOLD_PER_RAIL_LINE, AI_EARLY_HOLD_PER_ROAD_LINE
    from ai_specialties import PROFILES
    lines = ops.get_map().get_lines_by_name() or {}
    held = 0
    report = getattr(player, 'last_earnings_report', None) or {}
    last = {entry.get('name'): entry.get('net') for entry in report.get('lines') or []}
    fares = {entry.get('name'): entry.get('fares') for entry in report.get('lines') or []}
    for name in player.get_line_names() or []:
        line = lines.get(name)
        if line is not None and float(last.get(name, 0) or 0) <= 0:
            hold = (AI_EARLY_HOLD_PER_ROAD_LINE if _line_is_bus(line) or _line_is_ferry(line)
                    else AI_EARLY_HOLD_PER_RAIL_LINE)
            if fares.get(name):
                hold = min(hold, int(-float(last.get(name) or 0) * AI_EARLY_HOLD_LOSS_YEARS))
            held += hold
    queued = {}
    for build in ops.get_build_queue() or []:
        if build.get('player') is player and build.get('type') == 'line':
            data = build.get('data') or {}
            queued[data.get('name')] = bool(data.get('is_bus_line') or data.get('is_ferry_line'))
    held += sum(AI_EARLY_HOLD_PER_ROAD_LINE if road else AI_EARLY_HOLD_PER_RAIL_LINE for road in queued.values())
    if (PROFILES.get(_AI_TURN_SPECIALTY or '') or {}).get('mode') == 'rail':
        held += AI_EARLY_HOLD_PER_RAIL_LINE // 2
    return held


def _ai_switch_to_other_specialty(player) -> bool:
    """A company with two specialties builds its other kind of line for the rest of this turn
    (after a failed search). True if the specialty changed."""
    global _AI_TURN_SPECIALTY
    from ai_specialties import specialties_of
    kinds = specialties_of(player)
    if not any(s != _AI_TURN_SPECIALTY for s in kinds):
        return False
    at = kinds.index(_AI_TURN_SPECIALTY) if _AI_TURN_SPECIALTY in kinds else -1
    _AI_TURN_SPECIALTY = kinds[(at + 1) % len(kinds)]
    return True


# A kind of line whose searches found no place is left alone for this many years.
AI_KIND_RETRY_YEARS = 1
# With money for this many more lines (_ai_cash_expansion_lines) commuter rail is searched for first.
AI_RICH_COMMUTER_LINES = 4


def _ai_lines_on_the_way(ops, player) -> int:
    """How many new lines the company has in the build queue."""
    return len({(b.get('data') or {}).get('name') for b in ops.get_build_queue() or []
                if b.get('player') is player and b.get('type') == 'line'})


def _ai_idle_cash_lines(ops, player) -> int:
    """Lines a company that makes no money may have on the way because of its idle cash (0: no more than
    others): AI_IDLE_CASH_LINES_AT_ONCE with over AI_IDLE_CASH in hand that covers AI_IDLE_CASH_LOSS_YEARS
    years of last year's loss. The wealth tax takes a share of money that lies idle every year."""
    from game_presets import AI_IDLE_CASH, AI_IDLE_CASH_LINES_AT_ONCE, AI_IDLE_CASH_LOSS_YEARS
    loss = max(0.0, -float(getattr(player, 'last_year_net', 0) or 0))
    money = float(ops.get_player_money(player))
    if (money < float(ops.inflate_economic_value(AI_IDLE_CASH, max_factor=10.0))
            or money < loss * AI_IDLE_CASH_LOSS_YEARS):
        return 0
    return int(AI_IDLE_CASH_LINES_AT_ONCE)


def _ai_loss_is_small(ops, player) -> bool:
    """True for a company past its first years whose cash covers AI_SMALL_LOSS_YEARS years of last
    year's loss, or that has much idle cash (_ai_idle_cash_lines): usually its idle cash is what costs it (wealth tax), and investing it is the cure."""
    from game_presets import AI_CASH_EXPANSION_RESERVE, AI_SMALL_LOSS_YEARS
    loss = -float(getattr(player, 'last_year_net', 0) or 0)
    money = float(ops.get_player_money(player))
    if _ai_early_years(ops, player):
        return False
    return _ai_idle_cash_lines(ops, player) > 0 or (
        money > float(ops.inflate_economic_value(AI_CASH_EXPANSION_RESERVE, max_factor=10.0))
        and money >= loss * AI_SMALL_LOSS_YEARS)


# Money the company may borrow for the line it is searching for (_ai_line_on_credit), 0 otherwise,
# and the loan it took for the build under way.
_AI_BUILD_CREDIT = 0
_AI_BUILD_LOAN = None
# True while a stagnating company looks for a major project (_ai_line_on_credit): longer lines count.
_AI_MAJOR_PROJECT = False
# True while a new company looks for a first line that pays (_ai_open_with_a_paying_line).
_AI_OPENER_MUST_PAY = False


def _ai_stagnating(ops, player) -> bool:
    """A company that started no line for AI_STAGNATION_YEARS and is in its first AI_EARLY_LOAN_YEARS
    years, makes no profit, or whose profit hardly grew in AI_STAGNATION_PROFIT_YEARS years."""
    from game_presets import (
        AI_EARLY_LOAN_YEARS, AI_STAGNATION_GROWTH, AI_STAGNATION_PROFIT_YEARS, AI_STAGNATION_YEARS,
    )
    joined = getattr(player, '_ai_join_game_year', None)
    start = int(joined) if isinstance(joined, int) else _game_start_year(ops)
    year = int(ops.get_year())
    last = int(getattr(player, '_ai_last_line_year', None) or start)
    if year - last < int(AI_STAGNATION_YEARS):
        return False
    if year - start < int(AI_EARLY_LOAN_YEARS):
        return True
    net = float(getattr(player, 'last_year_net', 0) or 0)
    before = ai_last_settled_annual_net(player, year - int(AI_STAGNATION_PROFIT_YEARS))
    return net <= 0 or (before is not None and net < float(before) * AI_STAGNATION_GROWTH)


def _ai_build_loan_offer(ops, player, amount: int):
    """The lender's offer for ``amount`` on the longest term, or None when it is refused or rated
    less likely to be repaid than the company accepts for a line it is sure of."""
    from game_presets import (
        AI_BUILD_LOAN_MIN_REPAYMENT_CHANCE, AI_BUILD_LOAN_STAGNATING_REPAYMENT_CHANCE, LOAN_MAX_TERM_YEARS,
    )
    offer = ops.get_loan_offer(player, int(amount), LOAN_MAX_TERM_YEARS)
    floor = (AI_BUILD_LOAN_STAGNATING_REPAYMENT_CHANCE if _ai_stagnating(ops, player)
             else AI_BUILD_LOAN_MIN_REPAYMENT_CHANCE)
    return offer if offer.get('allowed') and offer['chance'] >= floor else None


def _ai_build_credit(ops, player) -> int:
    """The most the company could borrow now for a line it is sure of (0: nothing)."""
    from game_presets import AI_LOAN_SHRINK_FACTOR, LOAN_MAX_TERM_YEARS
    probe = ops.get_loan_offer(player, 0, LOAN_MAX_TERM_YEARS)
    amount = int(probe.get('maximum') or 0)
    while amount >= int(probe.get('minimum') or 1):
        if _ai_build_loan_offer(ops, player, amount) is not None:
            return amount
        amount = int(amount * AI_LOAN_SHRINK_FACTOR)
    return 0


def _ai_first_vehicle_price(ops, player, is_bus: bool) -> float:
    """The cheapest bus or train on the market (inflated AI_BUILD_LOAN_VEHICLE_MONEY when none is)."""
    from game_presets import AI_BUILD_LOAN_VEHICLE_MONEY
    from vehicle import Bus as BusVehicle, Locomotive, Trainset
    prices = []
    try:
        for sale in ops.game.get_marketplace().get_available_items(ops.get_year()) or []:
            vehicle = sale.get_item()
            if isinstance(vehicle, BusVehicle) if is_bus else (
                    isinstance(vehicle, Trainset)
                    or isinstance(vehicle, Locomotive) and not getattr(vehicle, 'can_have_railcars', False)):
                prices.append(float(ops.get_effective_marketplace_price_for_player(
                    player, sale.get_price(ops.get_year()))))
    except Exception:
        prices = []
    fallback = float(ops.inflate_economic_value(AI_BUILD_LOAN_VEHICLE_MONEY, max_factor=10.0))
    return min(prices) if prices else fallback


def _ai_line_ends_loss(ops, player, profit_in) -> bool:
    """Whether a planned line would earn as much as the company loses a year. Always True for a
    company in its first years, without lines, in profit, or losing little for its cash. (A small
    line would only take the place of the one that could save it.)"""
    loss = -float(getattr(player, 'last_year_net', 0) or 0)
    if (loss <= 0 or not getattr(player, 'is_ai', False) or not player.get_line_names()
            or _ai_early_years(ops, player) or _ai_loss_is_small(ops, player)):
        return True
    from game_presets import AI_EARLY_NEAR_YEARS
    # (one whose lines all lose money cannot be choosy: half of it is a start)
    return float(profit_in(AI_EARLY_NEAR_YEARS)) >= loss * (0.5 if _ai_all_lines_lose(ops, player) else 1.0)


def _ai_borrow_for_build(ops, player, cost: float, is_bus: bool, profit_in, length: float = 0.0) -> bool:
    """Right before the company builds a line costing ``cost``: True when it can pay for it, if
    need be with a loan taken now (only during _ai_line_on_credit). It borrows what is missing for
    the line, its stations, the vehicles its profit counts on, and AI_BUILD_LOAN_YEARS_HELD years of its losses and
    of the payments, and only when it is sure of the line: ``profit_in(years)`` (its yearly profit
    that many years on, after costs and tax, a cautious estimate) must cover the yearly payment
    AI_BUILD_LOAN_COVER times (AI_BUILD_LOAN_STAGNATING_COVER when stagnating) and earn the price
    back within AI_BUILD_LOAN_PAYBACK_YEARS. For a major project it borrows more, to keep a safe
    amount of cash (AI_LOAN_TARGET_CASH and AI_MAJOR_PROJECT_YEARS_HELD years of losses), if lenders agree. A losing company also needs the money to
    last until the line (``length``, grid) opens: one it would not live to open is no help."""
    global _AI_BUILD_LOAN
    from game_presets import AI_UNFINISHED_LINE_COST_SHARE, LINE_BUILD_SPEED_MULTIPLIER
    loss = max(0.0, -float(getattr(player, 'last_year_net', 0) or 0))
    until_open = 1.0 + (int(length) + 1) / max(0.1, float(LINE_BUILD_SPEED_MULTIPLIER))   # (years, by one crew)
    unfinished = until_open * AI_UNFINISHED_LINE_COST_SHARE * float(cost) if loss else 0.0
    small_loss = _ai_loss_is_small(ops, player)
    if not _ai_line_ends_loss(ops, player, profit_in):
        return False
    if not _AI_BUILD_CREDIT:
        return (loss <= 0 or small_loss or not player.get_line_names() or _ai_early_years(ops, player)
                or float(ops.get_player_money(player)) >= float(cost) + until_open * loss + unfinished)
    from game_presets import (
        AI_BUILD_LOAN_COVER, AI_BUILD_LOAN_PAYBACK_YEARS, AI_BUILD_LOAN_STAGNATING_COVER, AI_BUILD_LOAN_YEARS_HELD,
        AI_EARLY_NEAR_YEARS, AI_LOAN_ALMOST_BROKE_CASH, AI_LOAN_TARGET_CASH, AI_MAJOR_PROJECT_YEARS_HELD,
    )
    if _AI_BUILD_LOAN is not None:   # (the last try's build failed)
        _ai_return_build_loan(ops, player)
    # (the vehicles that profit counts on, at the price of the kind it was worked out with)
    fleet, price = int(getattr(ops, '_ai_best_fleet', 1) or 1), _ai_first_vehicle_price(ops, player, is_bus)
    car = ops.planned_street_car(player, is_bus)
    if car is not None:
        price = max(price, float(ops.get_effective_marketplace_price_for_player(player, car.get_price(int(ops.get_year())))))
    price_paid = unfinished + float(cost) + 2 * _ai_station_cost_each(ops) + fleet * price
    money, profit = float(ops.get_player_money(player)), None
    minimum = int(ops.get_loan_offer(player, 0)['minimum'])
    cover = AI_BUILD_LOAN_STAGNATING_COVER if _ai_stagnating(ops, player) else AI_BUILD_LOAN_COVER
    cushions = [(AI_BUILD_LOAN_YEARS_HELD, AI_LOAN_ALMOST_BROKE_CASH)]
    if _AI_MAJOR_PROJECT:
        cushions.insert(0, (AI_MAJOR_PROJECT_YEARS_HELD, AI_LOAN_TARGET_CASH))
    for years_held, cash_kept in cushions:
        years_held = max(years_held, until_open)
        missing = (price_paid + loss * years_held
                   + float(ops.inflate_economic_value(cash_kept, max_factor=10.0)) - money)
        if missing <= 0:   # (its own money pays for it: the usual checks a planned line passed are enough)
            return True
        if profit is None:
            profit = float(profit_in(AI_EARLY_NEAR_YEARS))
        if profit <= 0 or profit * AI_BUILD_LOAN_PAYBACK_YEARS < cost:
            continue
        offer = _ai_build_loan_offer(ops, player, max(int(missing * 1.1), minimum))
        if offer is not None:   # (and the payments until the line earns)
            offer = _ai_build_loan_offer(ops, player, int(offer['amount'] + years_held * offer['payment']))
        if offer is None or profit < cover * offer['payment']:
            continue
        result = ops.submit_move(player, 'take_loan', amount=offer['amount'], years=offer['years'])
        if result.get('success'):
            _AI_BUILD_LOAN = result
            return True
    return False


def _ai_return_build_loan(ops, player) -> None:
    """Pay back at once a loan taken for a build that then failed."""
    global _AI_BUILD_LOAN
    loan, _AI_BUILD_LOAN = _AI_BUILD_LOAN, None
    if loan is not None:
        index = len(ops.get_player_loans(player)) - 1
        ops.submit_move(player, 'repay_loan', index=index,
                        amount=min(int(loan['amount']), max(0, int(ops.get_player_money(player)))))


def _ai_line_on_credit(ops, player) -> list:
    """End of a turn in which a company that is not rich, or a new one that has stopped growing
    (_ai_stagnating), started no line: look for one it is sure
    will pay (_ai_borrow_for_build) and build it with borrowed money. After a search that found
    nothing it waits AI_BUILD_LOAN_RETRY_YEARS. A stagnating company looks every year for a major
    project, among more kinds of line (_ai_major_project_kinds). Returns (action, result) pairs."""
    global _AI_BUILD_CREDIT, _AI_BUILD_LOAN, _AI_MAJOR_PROJECT, _AI_TURN_SPECIALTY
    from game_presets import (
        AI_BUILD_LOAN_RETRY_YEARS, AI_BUILD_LOAN_SEARCH_SECONDS, AI_LOAN_ALMOST_BROKE_CASH, AI_MAJOR_PROJECT_SECONDS,
    )
    stagnating = _ai_stagnating(ops, player)
    year = int(ops.get_year())
    if (ops.is_player_eliminated(player) or _ai_lines_on_the_way(ops, player)
            or getattr(player, '_ai_last_line_year', None) == year
            or (_ai_cash_expansion_lines(ops, player) > 0 and not stagnating)
            or (int(getattr(player, '_ai_next_credit_search', 0) or 0) > year and not stagnating)
            or _ai_idle_lines_block_new_lines(ops, player)):
        return []
    credit = _ai_build_credit(ops, player)
    if credit <= 0:
        return []
    player._ai_next_credit_search = year + int(AI_BUILD_LOAN_RETRY_YEARS)
    keep = int(ops.inflate_economic_value(AI_LOAN_ALMOST_BROKE_CASH, max_factor=10.0))
    spend = int(ops.get_player_money(player)) + credit - keep
    game_map = ops.get_map()
    rng = _ai_rng(player, year, ops)
    kind, deadline = _AI_TURN_SPECIALTY, getattr(ops, '_ai_turn_deadline_mono', None)
    tally, bonus = getattr(ops, '_ai_turn_search', None), getattr(ops, '_ai_osm_build_cap_bonus', 0)
    commuter_next = getattr(player, 'ai_commuter_next_search_year', 0)
    built, tried = None, set()
    major = _ai_major_project_kinds(ops, player) if stagnating else []
    share = AI_MAJOR_PROJECT_SECONDS / len(major) if major else AI_BUILD_LOAN_SEARCH_SECONDS / 2
    if major:
        _AI_TURN_SPECIALTY = major[0]
    _AI_BUILD_CREDIT, _AI_BUILD_LOAN, _AI_MAJOR_PROJECT = credit, None, bool(major)
    try:
        ops._ai_turn_search = None
        ops._ai_osm_build_cap_bonus = 2 + int(getattr(ops, '_ai_osm_full_build_calls', 0) or 0)
        for _ in range(len(major) or 2):   # (its turn's kind of line, then another of its kinds)
            ops._ai_turn_deadline_mono = ai_clock.now() + share * AI_CLOCK_REAL_SECONDS
            ops._ai_route_time_given = 0
            player.ai_commuter_next_search_year = 0
            built = _try_build_line(ops, player, game_map, spend, year, rng=rng,
                                    existing_routes=_get_existing_line_routes_for_overlap(ops, game_map))
            if _ai_line_create_result_ok(built):
                break
            built = None
            tried.add(_AI_TURN_SPECIALTY)
            if major:
                if len(tried) >= len(major):
                    break
                _AI_TURN_SPECIALTY = major[len(tried)]
            elif not _ai_pick_open_kind(ops, player, tried):
                break
    finally:
        loan = _AI_BUILD_LOAN
        if built is None:
            _ai_return_build_loan(ops, player)
        _AI_BUILD_CREDIT, _AI_BUILD_LOAN, _AI_MAJOR_PROJECT, _AI_TURN_SPECIALTY = 0, None, False, kind
        ops._ai_turn_deadline_mono, ops._ai_turn_search, ops._ai_osm_build_cap_bonus = deadline, tally, bonus
        player.ai_commuter_next_search_year = commuter_next
    if built is None:
        return []
    player._ai_next_credit_search = year + 1
    return ([('take_loan', loan)] if loan else []) + [('create_line', built)]


def _ai_major_project_kinds(ops, player) -> list:
    """The kinds of line a stagnating company looks for a major project among: its own ones that are
    not at their line limit, railways (the most riders for the money) first, then the rest."""
    global _AI_TURN_SPECIALTY
    from ai_specialties import PROFILES, specialties_of
    from game_presets import AI_MAJOR_PROJECT_KINDS
    kept, kinds = _AI_TURN_SPECIALTY, []
    for kind in specialties_of(player):
        _AI_TURN_SPECIALTY = kind
        if kind not in kinds and not _ai_specialty_line_limit_reached(ops, player):
            kinds.append(kind)
    _AI_TURN_SPECIALTY = kept
    kinds.sort(key=lambda kind: (PROFILES.get(kind) or {}).get('mode') != 'rail')
    return kinds[:int(AI_MAJOR_PROJECT_KINDS)]


def _ai_give_route_time(ops) -> None:
    """At least AI_ROUTE_SECONDS on the turn clock for the routes of the pairs a search picked."""
    from game_presets import AI_ROUTE_SECONDS, AI_ROUTE_TIME_TIMES
    ends = getattr(ops, '_ai_turn_deadline_mono', None) if ops is not None else None
    given = int(getattr(ops, '_ai_route_time_given', 0) or 0)
    least = ai_clock.now() + AI_ROUTE_SECONDS * AI_CLOCK_REAL_SECONDS
    if isinstance(ends, (int, float)) and ends < least and given < int(AI_ROUTE_TIME_TIMES):
        ops._ai_turn_deadline_mono, ops._ai_route_time_given = least, given + 1


def _ai_early_years(ops, player) -> bool:
    """The company's first years (AI_EARLY_EXPANSION_YEARS), counted from when it joined."""
    from game_presets import AI_EARLY_EXPANSION_YEARS
    joined = getattr(player, '_ai_join_game_year', None)
    start = int(joined) if isinstance(joined, int) else _game_start_year(ops)
    return int(ops.get_year()) - start < int(AI_EARLY_EXPANSION_YEARS)


def _ai_open_more_early_lines(ops, player, game_map, current_year: int, rng, preset) -> list:
    """After its first line a new company opens more at once, the ones expected to pay, up to
    AI_EARLY_LINES_AT_ONCE being built: the best places go first. Returns the results."""
    from game_presets import AI_EARLY_LINES_AT_ONCE
    built, misses = [], 0
    while (_ai_lines_on_the_way(ops, player) < AI_EARLY_LINES_AT_ONCE and misses < 2
           and _ai_cash_expansion_lines(ops, player) > 0 and not _ai_turn_time_low(ops, 10.0)):
        from game_presets import AI_EARLY_EXPANSION_RESERVE
        spend = int(ops.get_player_money(player)) - int(ops.inflate_economic_value(AI_EARLY_EXPANSION_RESERVE, max_factor=10.0))
        line = _try_build_line(
            ops, player, game_map, spend, current_year, rng=rng,
            existing_routes=_get_existing_line_routes_for_overlap(ops, game_map, refresh=True), preset=preset)
        if _ai_line_create_result_ok(line):
            built.append(line)
        else:
            misses += 1
    return built


# Kinds of line a turn's searches go through at most, counting ones that found nothing lately.
AI_KINDS_SEARCHED_A_TURN = 2
# A company with idle cash that opened no line for this many years searches twice as long.
AI_LONG_SEARCH_AFTER_YEARS = 3


def _ai_years_without_new_line(ops, player) -> int:
    joined = getattr(player, '_ai_join_game_year', None)
    start = int(joined) if isinstance(joined, int) else _game_start_year(ops)
    return int(ops.get_year()) - int(getattr(player, '_ai_last_line_year', None) or start)


def _ai_kind_failed_lately(player, spec, current_year: int) -> bool:
    """True when a whole turn's searches in one of the last AI_KIND_RETRY_YEARS years found no
    place for a line of this kind (the company tries its other kinds first)."""
    failed = (getattr(player, '_ai_kind_failed_years', None) or {}).get(spec)
    return failed is not None and 0 < int(current_year) - int(failed) <= AI_KIND_RETRY_YEARS


def _ai_note_kind_search(player, spec, current_year: int, found: bool) -> None:
    failed = dict(getattr(player, '_ai_kind_failed_years', None) or {})
    failed.pop(spec, None)
    if not found:
        failed[spec] = int(current_year)
    player._ai_kind_failed_years = failed


def _ai_pick_open_kind(ops, player, tried=()) -> bool:
    """Set this turn's kind of line to one of the company's that may still find a place: not in
    ``tried``, not at its line limit, and not one that found nothing lately. False: none left."""
    global _AI_TURN_SPECIALTY
    from ai_specialties import specialties_of
    kept, year = _AI_TURN_SPECIALTY, int(ops.get_year())
    kinds = [k for k in specialties_of(player) if k not in tried]
    if kept in kinds:
        kinds.remove(kept)
        kinds.insert(0, kept)
    from ai_specialties import COMMUTER_RAIL
    if COMMUTER_RAIL in kinds and _ai_trunk_line_due(ops, player):
        _AI_TURN_SPECIALTY = COMMUTER_RAIL   # (the long line between major centres: _ai_try_trunk_line)
        return True
    if (COMMUTER_RAIL in kinds and _ai_cash_expansion_lines(ops, player) >= AI_RICH_COMMUTER_LINES
            and int(getattr(player, '_ai_commuter_missed_year', 0) or 0) not in (year, year - 1)):
        # Much idle cash: the kind that costs, and earns, the most is searched for first, while
        # there is time for it.
        kinds.remove(COMMUTER_RAIL)
        kinds.insert(0, COMMUTER_RAIL)
    for kind in kinds:
        _AI_TURN_SPECIALTY = kind
        if not _ai_kind_failed_lately(player, kind, year) and not _ai_specialty_line_limit_reached(ops, player):
            return True
    if _ai_cannot_wait(ops, player):
        # Money lies idle, or runs out: also the kinds that found nothing lately, longest ago first,
        # but only AI_KINDS_SEARCHED_A_TURN of them, each with time enough for a real search.
        failed = getattr(player, '_ai_kind_failed_years', None) or {}
        if len(set(tried) | {k for k, y in failed.items() if int(y) == year}) >= AI_KINDS_SEARCHED_A_TURN:
            kinds = []
        for kind in sorted(kinds, key=lambda k: int(failed.get(k, 0))):
            _AI_TURN_SPECIALTY = kind
            if int(failed.get(kind, 0)) != year and not _ai_specialty_line_limit_reached(ops, player):
                return True
    _AI_TURN_SPECIALTY = kept
    return False


def _ai_all_lines_lose(ops, player) -> bool:
    """True for a company that lost money last year on every line it ran, none of them opened since:
    waiting only spends what a better line would cost."""
    if float(getattr(player, 'last_year_net', 0) or 0) >= 0 or not player.get_line_names():
        return False
    report = getattr(player, 'last_earnings_report', None) or {}
    last = {entry.get('name'): float(entry.get('net') or 0) for entry in report.get('lines') or []}
    return bool(last) and all(last.get(name, 0.0) < 0 for name in player.get_line_names())


def _ai_must_invest(ops, player) -> bool:
    """A company in its first years, or whose lines all lose money: only a line with enough service, and the
    riders who come in time, gets it out of its losses (AI_OPENING_FLEETS, AI_RIDER_GROWTH_MOST)."""
    return getattr(player, 'is_ai', False) is True and (
        _ai_early_years(ops, player) or _ai_all_lines_lose(ops, player) or not player.get_line_names())


def _ai_rider_growth(ops, player, years: float, age: float = 0.0) -> float:
    """How many times today's riders a line of such a company, open for ``age`` years, should have ``years``
    years on, as its towns grow (the fares and travel of that year are counted apart). 1 for others."""
    from game_presets import AI_RIDER_GROWTH_MOST, AI_RIDER_GROWTH_YEARS
    if not _ai_must_invest(ops, player):
        return 1.0

    def since_opening(t):
        return 1.0 + float(AI_RIDER_GROWTH_MOST) * (1.0 - math.exp(-max(0.0, float(t)) / float(AI_RIDER_GROWTH_YEARS)))
    return since_opening(age + years) / since_opening(age)


def _ai_opener_losses_affordable(ops, player, cost: float, profit_in) -> bool:
    """Whether a first line costing ``cost`` leaves enough money for its losses (``profit_in(years)``: its
    yearly profit that many years on) until its riders have come."""
    from game_presets import AI_OPENER_LOSS_MAX_MONEY_SHARE, AI_OPENER_LOSS_YEARS
    left = float(ops.get_player_money(player)) - float(cost)
    middle = (int(AI_OPENER_LOSS_YEARS) + 1) // 2
    lost = sum(max(0.0, -float(profit_in(years))) for years in (1, middle, int(AI_OPENER_LOSS_YEARS)))
    return lost * AI_OPENER_LOSS_YEARS / 3.0 <= left * AI_OPENER_LOSS_MAX_MONEY_SHARE


def _ai_opening_fleet(ops, player, profit_in) -> int:
    """With how many vehicles a planned line, just judged worth building, opens: as many as that counted on.
    A company that must invest starts with what is best AI_EARLY_NEAR_YEARS years on (``profit_in(years)``)
    and adds the rest as riders come: a train costs as much every year whether anybody rides or not."""
    from game_presets import AI_EARLY_NEAR_YEARS
    fleet = int(getattr(ops, '_ai_best_fleet', 1) or 1)
    if fleet > 1 and _ai_must_invest(ops, player):
        profit_in(AI_EARLY_NEAR_YEARS)
        fleet = min(fleet, int(getattr(ops, '_ai_best_fleet', 1) or 1))
    return fleet


def _ai_rescue_money(ops, player) -> int:
    """What a company whose lines all lose money may put in a better one: all but
    AI_RESCUE_LOSS_YEARS_HELD years of its losses and AI_LOAN_ALMOST_BROKE_CASH (inflated). 0 for others."""
    if not _ai_all_lines_lose(ops, player):
        return 0
    from game_presets import AI_LOAN_ALMOST_BROKE_CASH, AI_RESCUE_LOSS_YEARS_HELD
    loss = -float(getattr(player, 'last_year_net', 0) or 0)
    return max(0, int(ops.get_player_money(player) - loss * AI_RESCUE_LOSS_YEARS_HELD
                      - ops.inflate_economic_value(AI_LOAN_ALMOST_BROKE_CASH, max_factor=10.0)))


def _ai_cannot_wait(ops, player) -> bool:
    """A company whose lines all lose money, or with money for another line and none opened for
    AI_LONG_SEARCH_AFTER_YEARS years, looks for one every year."""
    return bool(player.get_line_names()) and (_ai_all_lines_lose(ops, player) or (
        _ai_years_without_new_line(ops, player) >= AI_LONG_SEARCH_AFTER_YEARS
        and _ai_cash_expansion_lines(ops, player) > 0))


def _ai_specialty_line_limit_reached(ops, player) -> bool:
    """True when the company already runs (or is building) as many lines of the kind it builds
    this turn as that specialty allows."""
    from ai_specialties import PROFILES, max_lines
    limit = max_lines(_AI_TURN_SPECIALTY)
    if not limit or (_AI_TURN_SPECIALTY == 'commuter_rail' and _ai_trunk_line_due(ops, player)):
        return False
    profile = PROFILES.get(_AI_TURN_SPECIALTY or '') or {}
    try:
        map_lines = ops.get_map().get_lines_by_name() or {}
    except Exception:
        map_lines = {}
    names = set(player.get_line_names() or [])
    for build in (ops.get_build_queue() or []):
        if build.get('player') is player and build.get('type') == 'line':
            name = (build.get('data') or {}).get('name')
            data = build.get('data') or {}
            if name and not data.get('is_bus_line') and not data.get('is_ferry_line'):
                names.add(name)
    count = 0
    for name in names:
        line = map_lines.get(name)
        if line is not None and (_line_is_bus(line) or _line_is_ferry(line)):
            continue
        if _ai_line_service_type(name, line) == profile.get('service'):
            count += 1
    return count >= limit


def run_ai_turn(ops, player, progress_callback=None, deadline_sec=None, *, _street_index_retry=False):
    """One AI company's turn. It plans with its own rules (operations.ai_plan_checks: following
    streets, stop spacing, no doubling back...), stricter than the game's, and changes the game
    only by submitting moves, which the game checks by the rules every company plays by."""
    from operations import ai_plan_checks
    import gc
    # (looking for unreachable objects all over the game's data again and again took a tenth of the turn)
    collecting = gc.isenabled()
    gc.disable()
    try:
        with ai_plan_checks():
            return _run_ai_turn_impl(ops, player, progress_callback, deadline_sec,
                                     _street_index_retry=_street_index_retry)
    finally:
        if collecting:
            gc.enable()


def _run_ai_turn_impl(ops, player, progress_callback=None, deadline_sec=None, *, _street_index_retry=False):
    """Execute one AI turn (see ``_run_ai_turn``) building lines of the company's specialty."""
    global _AI_TURN_SPECIALTY, _AI_TURN_MAP, _AI_TURN_OVERLAP_SHARE
    previous = _AI_TURN_SPECIALTY
    previous_map = _AI_TURN_MAP
    previous_overlap = _AI_TURN_OVERLAP_SHARE
    _AI_TURN_OVERLAP_SHARE = _ai_overlap_share_for(player)
    jobs_before = _ai_line_jobs(ops, player) if ops is not None else 0
    # A company with no line (built or being built) builds one at once: any route will do, however
    # much of it other lines already run along (and see _try_build_ferry_line, and the retry with
    # its other specialty below).
    lineless = (not _street_index_retry and ops is not None and _player_is_ai(player) and jobs_before == 0)
    if lineless:
        _AI_TURN_OVERLAP_SHARE = 1.0
    try:
        _AI_TURN_MAP = ops.get_map() if ops is not None and hasattr(ops, 'get_map') else None
    except Exception:
        _AI_TURN_MAP = None
    try:
        if ops is not None and hasattr(ops, 'sync_line_job_owners'):
            ops.sync_line_job_owners()
    except Exception:
        pass
    try:
        from ai_specialties import assign_specialty, choose_build_specialty
        if getattr(player, 'is_ai', False) and ops is not None:
            assign_specialty(ops.get_game(), player)
            _AI_TURN_SPECIALTY = choose_build_specialty(ops, player, _ai_rng(player, ops.get_year(), ops))
            # A company with two specialties uses the other when this one is at its line limit.
            # (or when it found no place for one lately).
            _ai_pick_open_kind(ops, player)
    except Exception:
        _AI_TURN_SPECIALTY = None
    loan_actions = []
    if not _street_index_retry:
        try:
            loan_actions = _ai_manage_loans(ops, player)
        except Exception:
            loan_actions = []
    planning = not _street_index_retry and ops is not None and getattr(player, 'is_ai', False)
    if planning:
        ops._ai_schedule_plan = {}   # schedule changes wait for the end of the turn
    try:
        try:
            actions = _run_ai_turn(
                ops, player, progress_callback=progress_callback, deadline_sec=deadline_sec,
                _street_index_retry=_street_index_retry,
            )
            no_line_error = None
        except AIStreetComplianceError as exc:
            if not lineless:
                raise
            actions, no_line_error = [], exc
        if lineless and _ai_line_jobs(ops, player) == 0:
            # Still no line: try the company's other specialty before giving up.
            from ai_specialties import CITY_RAIL, _game_preset_name, map_allowed_specialties, specialties_of
            tried = _AI_TURN_SPECIALTY
            kinds = list(specialties_of(player))
            if CITY_RAIL not in kinds and CITY_RAIL in map_allowed_specialties(_game_preset_name(ops.get_game())):
                kinds.append(CITY_RAIL)
            for alternative in kinds:
                if alternative == tried or _ai_line_jobs(ops, player) > 0:
                    continue
                _AI_TURN_SPECIALTY = alternative
                try:
                    more = _run_ai_turn(
                        ops, player, progress_callback=progress_callback, deadline_sec=deadline_sec,
                        _street_index_retry=_street_index_retry,
                    )
                    actions = list(actions or []) + list(more or [])
                    no_line_error = None
                except AIStreetComplianceError as exc:
                    no_line_error = exc
        if no_line_error is not None and _ai_line_jobs(ops, player) == 0:
            raise no_line_error
        if planning:
            # Nothing built: perhaps a line sure enough to pay to borrow for.
            try:
                credit_actions = _ai_line_on_credit(ops, player)
            except AIStreetComplianceError:
                credit_actions = []
            except Exception:
                logger.exception("AI line on credit failed")
                credit_actions = []
            if not credit_actions and _ai_line_jobs(ops, player) <= jobs_before:
                try:
                    credit_actions = _ai_open_waiting_ferry(ops, player)
                except Exception:
                    logger.exception("AI ferry search failed")
            for action in credit_actions:
                if progress_callback:
                    progress_callback(player.get_name(), _format_ai_action(*action))
            actions = list(actions or []) + credit_actions
            # Whatever the turn did: repairs get workers, and every completed line runs vehicles.
            upkeep = []
            try:
                upkeep += ai_staff_line_repairs(ops, player)
                enacted = ai_enact_schedules_on_ready_lines(ops, player)
                if enacted:
                    upkeep.append(('set_schedule', {'lines': enacted}))
            except Exception:
                pass
            if upkeep:
                actions = list(actions or []) + upkeep
            # Each line's schedule changes at most once, right before the turn ends.
            applied = _ai_apply_schedule_plan(ops, player)
            if applied:
                actions = [a for a in (actions or []) if not (isinstance(a, tuple) and a and a[0] == 'set_schedule')]
                actions.append(('set_schedule', {'lines': applied}))
                if progress_callback:
                    progress_callback(player.get_name(), _format_ai_action('set_schedule', {'lines': applied}))
            # Last: with this turn's spending and timetables settled, borrow if the year end
            # would leave the company (almost) broke.
            try:
                survival = ai_year_end_survival_loan(ops, player)
            except Exception:
                survival = None
            if survival:
                actions = list(actions or []) + [('take_loan', survival)]
                if progress_callback:
                    progress_callback(player.get_name(), _format_ai_action('take_loan', survival))
        return loan_actions + list(actions or []) if loan_actions else actions
    finally:
        if planning and isinstance(getattr(ops, '_ai_schedule_plan', None), dict):
            try:
                _ai_apply_schedule_plan(ops, player)   # (a turn that stopped early)
            except Exception:
                ops._ai_schedule_plan = None
        _AI_TURN_SPECIALTY = previous
        _AI_TURN_MAP = previous_map
        _AI_TURN_OVERLAP_SHARE = previous_overlap
        if not _street_index_retry and ops is not None:
            ops._ai_turn_search = None  # searches outside a turn have no limits
            # A company playing to win that ends a turn with idle cash, nothing under
            # construction and no new line counts a dry turn (it may share more track next time).
            try:
                if ai_plays_to_win(player):
                    queued = _ai_line_jobs(ops, player) - len(player.get_line_names() or [])
                    if _ai_line_jobs(ops, player) > jobs_before or queued > 0 or not _ai_cash_expansion_lines(ops, player):
                        player._ai_dry_turns = 0
                    else:
                        player._ai_dry_turns = int(getattr(player, '_ai_dry_turns', 0) or 0) + 1
            except Exception:
                pass
        try:
            if getattr(player, 'is_ai', False) and ops is not None:
                _ai_hire_maintenance_workers(ops, player)
        except Exception:
            pass
        try:
            if not _street_index_retry and getattr(player, 'is_ai', False) and ops is not None:
                _ai_serve_every_line(ops, player)
                _ai_plan_weak_lines(ops, player)
                _ai_run_planned_fleets(ops, player)
        except Exception:
            pass
        try:
            if not _street_index_retry and ai_plays_to_win(player) and ops is not None:
                ai_put_idle_vehicles_on_lines(ops, player)
        except Exception:
            pass
        try:
            if not _street_index_retry and getattr(player, 'is_ai', False) and ops is not None:
                _ai_settle_engineers(ops, player)
        except Exception:
            pass
        try:   # (after the engineers are settled: trains no engineer drives are idle)
            if not _street_index_retry and getattr(player, 'is_ai', False) and ops is not None:
                ai_sell_unprofitable_idle_trainsets(ops, player)
                ai_sell_idle_buses_and_boats(ops, player)
        except Exception:
            pass
        try:   # (building starts this year, a company's first line included)
            if not _street_index_retry and getattr(player, 'is_ai', False) and ops is not None and any(
                    b.get('player') is player and ops.build_needs_construction_workers(b)
                    for b in ops.get_build_queue() or []):
                year = int(ops.get_year())
                _try_rent_workers(ops, player, year, int(player.get_money()) - _inflate_econ(ops, year, 3000))
                ops.submit_move(player, 'auto_assign_workers')
        except Exception:
            pass
        try:
            if not _street_index_retry and getattr(player, 'is_ai', False) and ops is not None:
                _ai_release_idle_construction_workers(ops, player)
        except Exception:
            pass


def _ai_release_idle_construction_workers(ops, player) -> int:
    """End of an AI turn: let go of construction workers it has no line work for (wages are paid
    for every worker still rented at the year end, and hiring again later costs nothing extra).
    Keeps as many as its queued line, extension and repair jobs use, at least one per job.
    Returns how many were let go."""
    from worker import CONSTRUCTION_WORKER
    if not hasattr(ops, 'fire_workers'):
        return 0
    have = int(player.get_construction_worker_count() or 0)
    if have <= 0:
        return 0
    jobs = [b for b in (ops.get_build_queue() or []) if b.get('player') is player
            and b.get('type') in ('line', 'line_extension', 'line_repair')]
    assigned = sum(int(b.get('assigned_workers', 0) or 0) for b in jobs)
    keep = max(assigned, len(jobs))
    idle = have - keep
    if hasattr(ops, 'get_max_fireable_workers'):
        idle = min(idle, int(ops.get_max_fireable_workers(player, CONSTRUCTION_WORKER.name) or 0))
    if idle <= 0:
        return 0
    try:
        r = ops.submit_move(player, 'fire_workers', worker_type_name=CONSTRUCTION_WORKER.name, quantity=idle)
    except Exception:
        return 0
    return idle if isinstance(r, dict) and r.get('success') else 0


def _ai_vehicle_fits_line(vehicle, line) -> bool:
    from vehicle import Trainset, Bus as BusVehicle, Ferry as FerryVessel, Boat
    if _line_is_ferry(line):
        return isinstance(vehicle, (FerryVessel, Boat))
    if _line_is_bus(line):
        return isinstance(vehicle, BusVehicle)
    return isinstance(vehicle, Trainset)


def _ai_borrow_vehicle_from_other_line(ops, player, lines: dict, line_name: str, line) -> bool:
    """Move one fitting vehicle onto ``line`` from the company's line with the most (a line
    keeps at least one). True if one moved."""
    from vehicle import Trainset
    donors = []
    for name in player.get_line_names() or []:
        donor = lines.get(name)
        if donor is None or donor is line:
            continue
        fitting = [v for v in (getattr(donor, 'vehicles', None) or []) if _ai_vehicle_fits_line(v, line)]
        if len(getattr(donor, 'vehicles', None) or []) >= 2 and fitting:
            donors.append((-len(donor.vehicles), name, donor, fitting[-1]))
    for _n, name, donor, vehicle in sorted(donors, key=lambda d: (d[0], d[1])):
        try:
            if isinstance(vehicle, Trainset):
                ops.submit_move(player, 'unassign_trainset', trainset=vehicle)
                if _ai_assign_vehicle(ops, player, ops.get_map(), line_name, line):
                    return True
            else:
                _ai_assign_move(ops, player, 'vehicle', vehicle=vehicle, line_name=line_name)
                return True
        except Exception:
            continue
    return False


def _ai_serve_every_line(ops, player) -> list:
    """End of an AI turn: every finished line runs vehicles. For each line ready to earn with
    none: a spare vehicle of the company's, else one moved from its best-served line, else one
    bought (with any of its money), then at least the minimum timetable.
    Returns the names of lines that got a vehicle."""
    game_map = ops.get_map()
    lines = game_map.get_lines_by_name() or {}
    served = []
    for name in list(player.get_line_names() or []):
        line = lines.get(name)
        if line is None or getattr(line, 'vehicles', None) or ops.get_game().line_still_being_built(name):
            continue
        if _line_complete_station_count(line) < 2 or not ops.line_is_ready_to_earn(line, player):
            continue
        ok = _ai_assign_vehicle(ops, player, game_map, name, line)
        if not ok:
            ok = _ai_borrow_vehicle_from_other_line(ops, player, lines, name, line)
        if not ok:
            try:
                ok = _ai_put_vehicle_on_line(ops, player, game_map, name, line)
            except Exception:
                ok = False
        if not ok and not _line_is_ferry(line):
            wanted = _ai_line_vehicle_class(name, line)
            for sale in _ai_vehicle_offers(ops, player, line, wanted, budget_share=1.0):
                if _ai_buy_vehicle_sale(ops, player, sale, budget_share=1.0):
                    ok = _ai_assign_vehicle(ops, player, game_map, name, line)
                    break
        if not ok and _line_is_ferry(line):
            from vehicle import Ferry as FerryVessel
            if _ai_buy_road_or_water_vehicle(ops, player, FerryVessel, 'ferries', 0, line) is not None:
                ok = _ai_assign_vehicle(ops, player, game_map, name, line)
        if not ok:
            continue
        served.append(name)
        sched = getattr(line, 'schedule', None) or {}
        if all(float(sched.get(p, 0) or 0) <= 0 for p in ('peak', 'off_peak', 'night')):
            for period, value in AI_MIN_SERVICE_SCHEDULE.items():
                try:
                    _ai_set_schedule(ops, line, period, float(value))
                except Exception:
                    pass
    return served


def _ai_planned_line_fares(ops, player, line, vehicles: int, years: int = 0) -> float:
    """What one of the company's lines should take in fares ``years`` years on with ``vehicles`` vehicles and
    a normal upkeep (as its planned lines are judged)."""
    import ridership_matrix
    year, bus = int(ops.get_year()) + int(years), _line_is_bus(line)
    speed = _ai_line_speed(ops, line) or ops.planned_vehicle_speed(player, bus)   # (vehicles: none yet)
    fare = ops.planned_line_fare(year, line.route_length_miles(), speed, stops=line.stops_on_the_way(), pace=line.running_pace())
    riders = ridership_matrix.estimate_planned_route_riders(
        ops, [tuple(p[:2]) for p in line.get_route()], year, fare=fare, vehicles=vehicles,
        speed_mph=speed, pace=line.running_pace(),
        stops=[(float(st.get_x()), float(st.get_y())) for st in ops.line_stations_in_order(line)],
        exclude_lines=(line.get_name(),), quality=_ai_planned_quality(bus), seats=ops._planned_vehicle_seats(player, bus))
    age = max(0, int(ops.get_year()) - int(getattr(line, '_ai_opened_year', None) or ops.get_year()))
    return riders * fare * _ai_planned_quality_factor(bus) * _ai_rider_growth(ops, player, years, age)


def _ai_plan_weak_lines(ops, player) -> None:
    """Lines of a company that must invest (_ai_must_invest) with too few vehicles to be worth waiting for:
    hardly anybody rides, so last year's riders never justify more. They are judged like planned lines
    instead, with a proper fleet, and get it when that should pay within AI_EARLY_NEAR_YEARS years
    (_ai_run_planned_fleets)."""
    from game_presets import AI_EARLY_NEAR_YEARS, AI_OPENING_FLEETS, AI_PLANNED_FLEETS, AI_WEAK_LINE_CHECK_YEARS
    if not _ai_must_invest(ops, player):
        return
    year, lines = int(ops.get_year()), ops.get_map_lines() or {}
    planned = dict(getattr(player, '_ai_fleet_planned', None) or {})
    for name in player.get_line_names() or []:
        line = lines.get(name)
        if line is None or _line_is_ferry(line) or len(line.get_stations() or []) < 2:
            continue
        if getattr(line, '_ai_opened_year', None) is None:
            line._ai_opened_year = year
        have, bus = len(line.vehicles or []), _line_is_bus(line)
        fleets = AI_PLANNED_FLEETS if bus else AI_OPENING_FLEETS
        if (not have or name in planned or have >= fleets[-1]
                or year < int(getattr(line, '_ai_weak_check', None) or 0) or _ai_turn_time_low(ops, 3.0)):
            continue
        line._ai_weak_check = year + int(AI_WEAK_LINE_CHECK_YEARS)
        ahead, route = int(AI_EARLY_NEAR_YEARS), [tuple(p[:2]) for p in line.get_route()]
        try:
            keep = ops.fare_keep_share(player, year + ahead) * _ai_experience_factor(ops, bus)

            def profit(fleet):
                return _ai_planned_line_fares(ops, player, line, fleet, ahead) * keep - ops.estimate_planned_line_yearly_costs(
                    route, year + ahead, player, is_bus=bus, stop_spacing=_get_ai_planned_stop_spacing(ops, bus), vehicles=fleet)
            offers = {n: share for n, share in _ai_planned_fleets(ops, player, 0.0, bus) if n > have}
            best = max(offers, key=lambda n: profit(n) - offers[n], default=None)
            if best is not None and profit(best) - offers[best] > max(0.0, profit(have)):
                planned[name] = best
        except Exception:
            logger.exception("AI look at a weak line failed")
    player._ai_fleet_planned = planned


def _ai_run_planned_fleets(ops, player) -> None:
    """A line planned to pay with several vehicles opens with them: once it runs its first one it gets
    the rest, while the money above AI_EARLY_EXPANSION_RESERVE lasts, and a timetable for them. Only a
    company that made money last year, or one that must invest to get anywhere (_ai_must_invest), takes
    trains on the plan's word: others wait for riders."""
    from game_presets import AI_EARLY_EXPANSION_RESERVE
    planned = dict(getattr(player, '_ai_fleet_planned', None) or {})
    trusted = float(getattr(player, 'last_year_net', 0) or 0) > 0 or _ai_must_invest(ops, player)
    game_map = ops.get_map()
    lines = game_map.get_lines_by_name() or {}
    reserve = int(ops.inflate_economic_value(AI_EARLY_EXPANSION_RESERVE, max_factor=10.0))
    for name, fleet in list(planned.items()):
        line = lines.get(name)
        if line is None or name not in (player.get_line_names() or []):
            if not _ai_line_has_pending_build(ops, player, name):
                planned.pop(name)
            continue
        if not line.vehicles:
            continue
        planned.pop(name)
        before = len(line.vehicles)
        while len(line.vehicles) < fleet and _ai_add_vehicle_to_full_line(
                ops, player, game_map, name, line, reserve, worth_it=trusted):
            pass
        if len(line.vehicles) > before:
            # (while a company makes no money its lines run at the peak only: few ride besides)
            earning = float(getattr(player, 'last_year_net', 0) or 0) > 0
            for period, share in (('peak', 1.0), ('off_peak', 0.5 if earning else 0.0)):
                _ai_set_schedule(ops, line, period, share * float(line.get_max_frequency_per_hour(period) or 0))
    player._ai_fleet_planned = planned


def ai_plays_to_win(player) -> bool:
    """AI companies that joined during the game (random spawns) play to win: every vehicle they
    own runs on a line, and they keep searching for new lines longer while they have idle cash."""
    return bool(getattr(player, 'is_ai', False)) and (
        bool(getattr(player, 'ai_plays_to_win', False))
        or getattr(player, '_ai_join_game_year', None) is not None)


def ai_put_idle_vehicles_on_lines(ops, player) -> list:
    """End of a turn: put every vehicle the company owns that runs on no line onto one of its
    lines that can take it (trainsets on the rail line that suits them best, buses on the bus
    line, boats on the ferry line with the fewest vehicles; these only where one more pays,
    _ai_one_more_vehicle_pays). The same assignments a person can
    make; engineers are settled after. Returns [(vehicle name, line name)]."""
    from vehicle import Bus as BusVehicle, Ferry as FerryVessel, Boat
    lines = ops.get_map().get_lines_by_name() or {}
    own = [n for n in (player.get_line_names() or []) if n in lines
           and ops.line_is_ready_to_earn(lines[n], player)]
    if not own:
        return []
    placed = []
    rail = [n for n in own if not _line_is_bus(lines[n]) and not _line_is_ferry(lines[n])]
    for ts in list(ops.get_unassigned_trainsets(player) or []):
        if not rail:
            break
        try:
            best = _pick_best_line_for_trainset(ops, player, ts, rail) or min(
                rail, key=lambda n: len(getattr(lines[n], 'vehicles', None) or []))
        except Exception:
            best = min(rail, key=lambda n: len(getattr(lines[n], 'vehicles', None) or []))
        for name in [best] + [n for n in rail if n != best]:
            try:
                _ai_assign_move(ops, player, 'vehicle', vehicle=ts, line_name=name)
                placed.append((getattr(ts, 'name', 'trainset'), name))
                break
            except Exception:
                continue
    for v in list(ops.get_unassigned_road_and_water_vehicles(player) or []):
        if isinstance(v, BusVehicle):
            fits = [n for n in own if _line_is_bus(lines[n])]
        elif isinstance(v, (FerryVessel, Boat)):
            fits = [n for n in own if _line_is_ferry(lines[n])]
        else:
            fits = []
        for name in sorted(fits, key=lambda n: len(getattr(lines[n], 'vehicles', None) or [])):
            if not _ai_one_more_vehicle_pays(ops, player, lines[name]):
                continue   # (it waits as a spare, and is sold if it is never needed)
            try:
                _ai_assign_move(ops, player, 'vehicle', vehicle=v, line_name=name)
                placed.append((getattr(v, 'name', 'vehicle'), name))
                break
            except Exception:
                continue
    return placed


def _ai_settle_engineers(ops, player) -> int:
    """End of an AI turn: every train on a line needs an engineer. Rent one for each train
    without (while the company can pay and its engineers are not on strike); take the rest off
    their lines, keeping each line's last vehicle when possible. Returns trains taken off."""
    from worker import ENGINEER
    year = ops.get_year()
    ops.game.drop_unowned_trainsets_from_lines(player)
    shortfall = int(player.get_assigned_trainsets_count() or 0) - int(player.get_engineer_count() or 0)
    if shortfall <= 0:
        return 0
    if not ops.player_has_active_worker_strike(player):
        while shortfall > 0:
            try:
                if ops.calculate_worker_rental_cost(ENGINEER, 1, year) > ops.get_player_money(player):
                    break
                ops.submit_move(player, 'rent_workers', worker_type=ENGINEER, quantity=1)
            except Exception:
                break
            shortfall -= 1
    shortfall = int(player.get_assigned_trainsets_count() or 0) - int(player.get_engineer_count() or 0)
    if shortfall <= 0:
        return 0
    lines = ops.get_map().get_lines_by_name() or {}
    # Trains from the busiest-served lines first; a line keeps its last vehicle unless every
    # line is down to one.
    counts = {}
    for name, line in lines.items():
        counts[name] = len(getattr(line, 'vehicles', None) or [])
    removed = 0
    while removed < shortfall:
        assigned = list(player.get_assigned_trainsets())
        if not assigned:
            break
        # (a train whose line is gone goes first)
        ts = max(assigned, key=lambda t: counts.get(t.get_line_assignment(), 10 ** 6))
        if ts.get_line_assignment() in counts:
            counts[ts.get_line_assignment()] -= 1
        ops.game.detach_trainset_from_lines(ts)
        if ts.get_line_assignment() is not None:
            ts.assign_to_line(None)
        removed += 1
    return removed


from game_presets import AI_LOAN_SHRINK_FACTOR


def _ai_manage_loans(ops, player) -> list:
    """Borrow only when the company needs it (loans cost money); repay early when rich.

    It borrows when its cash would not cover its losses for AI_LOAN_DISTRESS_RUNWAY_YEARS (early
    in the game, AI_EARLY_LOAN_RUNWAY_YEARS), or when it is almost broke (then back up to
    AI_LOAN_TARGET_CASH, inflated). Offers must rate repayment at least
    AI_LOAN_MIN_REPAYMENT_CHANCE (lower when losing money early, or close to bankruptcy). It takes
    the shortest term whose yearly payment fits in half its net income, else the longest (early
    in the game always the longest). Above AI_LOAN_REPAY_CASH_MULTIPLE times the target it pays
    down its dearest loan (not while losing money early in the game).
    Returns (action, result) pairs for what it did.
    """
    from game_presets import (
        AI_LOAN_MIN_REPAYMENT_CHANCE, AI_LOAN_REPAY_CASH_MULTIPLE, AI_LOAN_TARGET_CASH,
        LOAN_MAX_TERM_YEARS, LOAN_MIN_TERM_YEARS,
    )
    if not getattr(player, 'is_ai', False) or ops is None or not hasattr(ops, 'get_loan_offer'):
        return []
    if hasattr(ops, 'is_player_eliminated') and ops.is_player_eliminated(player):
        return []
    from game_presets import (
        AI_EARLY_LOAN_MIN_REPAYMENT_CHANCE, AI_EARLY_LOAN_RUNWAY_YEARS, AI_EARLY_LOAN_YEARS,
        AI_LOAN_ALMOST_BROKE_CASH, AI_LOAN_DISTRESS_MIN_REPAYMENT_CHANCE, AI_LOAN_DISTRESS_RUNWAY_YEARS,
    )
    actions = []
    money = int(ops.get_player_money(player))
    target = int(ops.inflate_economic_value(AI_LOAN_TARGET_CASH, max_factor=10.0))
    try:
        net = float(ops.get_player_financial_summary(player, ops.get_year()).get('net', 0) or 0)
    except Exception:
        net = 0.0
    loss = max(0.0, -net, -float(getattr(player, 'last_year_net', 0) or 0))
    # Early in the game a company losing money covers more years of losses, on long terms,
    # and repays nothing early.
    early = loss > 0 and _years_from_game_start(ops, ops.get_year()) < AI_EARLY_LOAN_YEARS
    loans_now = ops.get_player_loans(player)
    if loans_now and not early and money > target * AI_LOAN_REPAY_CASH_MULTIPLE:
        index = max(range(len(loans_now)), key=lambda i: loans_now[i]['rate'])
        spare = money - target * (AI_LOAN_REPAY_CASH_MULTIPLE - 1)
        result = ops.submit_move(player, 'repay_loan', index=index, amount=min(spare, loans_now[index]['balance']))
        if result.get('success'):
            actions.append(('repay_loan', result))
        return actions
    # Only borrow what is needed: enough to cover the losses for the runway years, or (almost
    # broke) back up to the target.
    runway = AI_EARLY_LOAN_RUNWAY_YEARS if early else AI_LOAN_DISTRESS_RUNWAY_YEARS
    needed = int(loss * runway)
    almost_broke = money < int(ops.inflate_economic_value(AI_LOAN_ALMOST_BROKE_CASH, max_factor=10.0))
    if almost_broke:
        needed = max(needed, target)
    distressed = almost_broke or (loss > 0 and money < loss * AI_LOAN_DISTRESS_RUNWAY_YEARS)
    if money >= needed:
        return actions
    target = needed
    probe = ops.get_loan_offer(player, 0)
    amount = min(target - money, probe['maximum'])
    if amount < probe['minimum']:
        return actions
    min_chance = AI_LOAN_MIN_REPAYMENT_CHANCE * (0.5 if money < 0 else 1.0)
    if early:
        min_chance = min(min_chance, AI_EARLY_LOAN_MIN_REPAYMENT_CHANCE)
    if distressed:
        min_chance = min(min_chance, AI_LOAN_DISTRESS_MIN_REPAYMENT_CHANCE)
    terms = list(range(LOAN_MIN_TERM_YEARS, LOAN_MAX_TERM_YEARS + 1, 5))
    if early:
        terms = [LOAN_MAX_TERM_YEARS]  # smallest yearly payments while the network grows
    # Lenders rate a smaller loan as likelier to be repaid: when the whole amount is refused,
    # borrow less rather than nothing.
    while True:
        chosen = None
        for years in terms:
            offer = ops.get_loan_offer(player, amount, years)
            if not offer.get('allowed') or offer['chance'] < min_chance:
                continue
            chosen = offer
            if net > 0 and offer['payment'] <= net / 2:
                break
        if chosen is not None or amount <= probe['minimum']:
            break
        amount = max(int(probe['minimum']), int(amount * AI_LOAN_SHRINK_FACTOR))
    if chosen is None:
        return actions
    result = ops.submit_move(player, 'take_loan', amount=chosen['amount'], years=chosen['years'])
    if result.get('success'):
        actions.append(('take_loan', result))
    return actions


def _ai_projected_year_end_cash(ops, player) -> int:
    """Cash the company expects to have after this year end: its money now, less the larger of
    the forecast loss and last year's loss, less this year's loan payments."""
    money = int(ops.get_player_money(player))
    try:
        net = float(ops.get_player_financial_summary(player, ops.get_year()).get('net', 0) or 0)
    except Exception:
        net = 0.0
    loss = max(0.0, -net, -float(getattr(player, 'last_year_net', 0) or 0))
    payments = sum(int(loan.get('payment', 0) or 0) for loan in (ops.get_player_loans(player) or []))
    return int(money - loss - payments)


def ai_year_end_survival_loan(ops, player) -> Optional[dict]:
    """End of an AI turn, after its spending: if the coming year end would leave the company
    below AI_LOAN_ALMOST_BROKE_CASH (inflated), borrow now, while lenders still will. Normally it
    accepts offers rated at least AI_LOAN_DISTRESS_MIN_REPAYMENT_CHANCE; when the year end would
    otherwise bankrupt it, any loan the lenders allow that keeps it above zero (a risky loan
    beats bankruptcy). Longest term first (smallest payments); smaller amounts when refused.
    The same take_loan a person uses."""
    from game_presets import (
        AI_LOAN_ALMOST_BROKE_CASH, AI_LOAN_DISTRESS_MIN_REPAYMENT_CHANCE, LOAN_MAX_TERM_YEARS,
        LOAN_MIN_TERM_YEARS,
    )
    if not getattr(player, 'is_ai', False) or ops is None or not hasattr(ops, 'get_loan_offer'):
        return None
    if hasattr(ops, 'is_player_eliminated') and ops.is_player_eliminated(player):
        return None
    projected = _ai_projected_year_end_cash(ops, player)
    cushion = int(ops.inflate_economic_value(AI_LOAN_ALMOST_BROKE_CASH, max_factor=10.0))
    if projected >= cushion:
        return None
    probe = ops.get_loan_offer(player, 0, LOAN_MAX_TERM_YEARS)
    minimum, maximum = int(probe['minimum']), int(probe['maximum'])
    wanted = min(maximum, int((cushion - projected) * 1.1))
    if wanted < minimum:
        return None
    # (a new loan's first payment falls due at this year end too: need a little over the gap)
    must = max(minimum, -projected + 1)
    life_or_death = projected <= 0
    floor = 0.0 if life_or_death else AI_LOAN_DISTRESS_MIN_REPAYMENT_CHANCE
    terms = list(range(LOAN_MAX_TERM_YEARS, LOAN_MIN_TERM_YEARS - 1, -5))
    amount = wanted
    while True:
        for years in terms:
            offer = ops.get_loan_offer(player, amount, years)
            if offer.get('allowed') and offer['chance'] >= floor:
                result = ops.submit_move(player, 'take_loan', amount=offer['amount'], years=offer['years'])
                return result if result.get('success') else None
        lowest = must if life_or_death else minimum
        if amount <= lowest:
            return None
        amount = max(lowest, int(amount * AI_LOAN_SHRINK_FACTOR))


def ai_emergency_loan(ops, player) -> Optional[dict]:
    """Last chance before bankruptcy: an AI company at or below zero takes any loan lenders
    will offer that brings it back above zero (longest term, so the payments are smallest)."""
    from game_presets import AI_LOAN_ALMOST_BROKE_CASH, LOAN_MAX_TERM_YEARS
    if not getattr(player, 'is_ai', False) or ops is None or not hasattr(ops, 'get_loan_offer'):
        return None
    money = int(ops.get_player_money(player))
    if money > 0:
        return None
    cushion = int(ops.inflate_economic_value(AI_LOAN_ALMOST_BROKE_CASH, max_factor=10.0))
    try:
        probe = ops.get_loan_offer(player, 0, LOAN_MAX_TERM_YEARS)
        amount = min(int(probe['maximum']), -money + cushion)
        if amount < int(probe['minimum']) or amount <= -money:
            return None
        result = ops.submit_move(player, 'take_loan', amount=amount, years=LOAN_MAX_TERM_YEARS)
    except Exception:
        return None
    return result if result.get('success') else None


def _run_ai_turn(ops, player, progress_callback=None, deadline_sec=None, *, _street_index_retry=False):
    """Execute one AI turn. Returns list of (action_name, result_dict) for actions taken.
    AI takes up to 3 actions per turn: (1) Build/Extend line including stations, (2) Focus (lobby/marketplace),
    (3) Situational (rent workers, buy, etc.). If one fails, another may substitute.
    progress_callback: optional callable(player_name, action_name) for investigative mode.
    deadline_sec: optional wall-clock cap (defaults to AI_TURN_TIME_BUDGET_SEC); checked in the main action loop.
    Post-game survival scores (``ai_training.compute_survival_score``) rank training runs only; they do not
    change ``ai_focus`` or in-turn AI logic.
    """
    if not getattr(player, 'is_ai', False):
        return []
    if ops and hasattr(ops, 'is_player_eliminated') and ops.is_player_eliminated(player):
        return []

    game_map = ops.get_map() if ops else None
    map_preset = getattr(game_map, 'map_preset_name', None) if game_map else None
    from map_preset_loader import load_map_preset, preset_ai_uses_street_network
    current_year = ops.get_year()
    game_start_year = _game_start_year(ops)
    first_calendar_year = (int(current_year) == game_start_year)
    years_from_start = _years_from_game_start(ops, current_year)
    early_growth = years_from_start < AI_EARLY_GROWTH_YEARS
    sustained_profit_phase = years_from_start > AI_BOOTSTRAP_TURNS
    last_settled_net = ai_last_settled_annual_net(player, current_year)
    had_negative_settled_year = (
        sustained_profit_phase and last_settled_net is not None and last_settled_net <= 0
    )
    # Load preset once per turn (avoids repeated load_map_preset in build/ferry/extend)
    preset = None
    if map_preset:
        try:
            preset = load_map_preset(map_preset)
        except Exception:
            pass

    if (
        preset is not None
        and game_map is not None
        and not _street_index_retry
        and _preset_requires_street_polylines(game_map, preset)
        and not _ai_osm_street_routing_data_available(game_map, map_preset or '')
    ):
        try:
            _ai_try_ensure_street_spatial_index_loaded(game_map, map_preset or '')
        except Exception:
            pass

    # Focus and difficulty are set at player creation from canonical game preset values.
    focus = _normalize_ai_focus(getattr(player, 'ai_focus', None))
    difficulty = getattr(player, 'ai_difficulty', None) or AI_DEFAULT_DIFFICULTY
    if hasattr(player, 'ai_difficulty'):
        player.ai_difficulty = difficulty
    results = []
    money = ops.get_player_money(player)
    _ai_clear_street_compliance_trace(ops, player)
    _turn_ctx = {
        'route_extend_ok': False,
        'min_extend_spendable': 0,
        'extension_profit_gate': False,
        'points_with_pop': None,
    }

    # Per-player RNG (same seed order as before so reserve/build choices unchanged for survival)
    rng = _ai_rng(player, current_year, ops)
    infl_general = (
        ops.get_inflation_factor_for_economy(10.0)
        if ops is not None and hasattr(ops, 'get_inflation_factor_for_economy')
        else None
    )
    if infl_general is None:
        from inflation_utils import get_inflation_factor
        sy_inf, ey_inf = _timeline_year_span(ops)
        infl_general = get_inflation_factor(
            current_year, start_year=sy_inf, end_year=ey_inf, max_factor=10.0,
        )

    def _inf(base: float) -> int:
        return max(1, int(round(float(base) * infl_general)))

    # Existing-route cache is used by both OSM and non-OSM builds.
    existing_routes = _get_existing_line_routes_for_overlap(ops, game_map)
    # Population sorting is expensive on large OSM presets; compute lazily after any first-turn OSM fast-path.
    points_with_pop = None

    has_assets = (len(player.get_line_names()) > 0 or len(player.get_trainsets()) > 0)
    ai_join_first_line_pending = _ai_join_year_pending_first_line(ops, player, current_year)
    first_turn_opener = (first_calendar_year or ai_join_first_line_pending) and not has_assets
    opener_overlap_routes = _ai_opener_overlap_routes(
        existing_routes,
        first_calendar_year=first_calendar_year,
        ai_join_first_line_pending=ai_join_first_line_pending,
    )

    _turn_start = ai_clock.now()
    _turn_budget_sec = max(1.0, float(deadline_sec if deadline_sec is not None else AI_TURN_TIME_BUDGET_SEC))
    if first_turn_opener and _ai_map_uses_street_build(game_map, preset):
        _turn_budget_sec = max(_turn_budget_sec, 90.0)
    if ops is not None:
        ops._ai_turn_deadline_mono = _turn_start + _turn_budget_sec * AI_CLOCK_REAL_SECONDS
    _ai_begin_line_build_turn(ops)

    def _turn_time_exceeded() -> bool:
        return _ai_turn_time_exceeded(ops)

    # Fast OSM opener before reserve/finance scans (multi-AI turn 1 timeout fix on street maps).
    if first_turn_opener:
        build_queue_early = ops.get_build_queue() if hasattr(ops, 'get_build_queue') else []
        my_line_builds_early = [
            b for b in build_queue_early
            if b.get('player') == player and b.get('type') in ('line', 'line_extension')
        ]
        osm_opener_map = _ai_map_uses_street_build(game_map, preset)
        if not my_line_builds_early and osm_opener_map:
            try:
                from game_presets import AI_FIRST_LINE_MAX_MONEY_SHARE
                budget = min(max(_inf(500), int(ops.get_player_money(player) * AI_FIRST_LINE_MAX_MONEY_SHARE)),
                             _inf(120000))
                def _opener():
                    return _try_ai_two_point_line_build(
                        ops, player, game_map, budget, current_year, rng, preset,
                        existing_routes=opener_overlap_routes, relaxed=True,
                    )
                direct = _ai_open_with_a_paying_line(ops, player, game_map, _opener)
                if _ai_line_create_result_ok(direct):
                    _ai_mark_first_year_opener_attempted(ops)
                    results.append(('create_line', direct))
                    results.extend(('create_line', line) for line in _ai_open_more_early_lines(
                        ops, player, game_map, current_year, rng, preset))
                    validate_ai_turn_results(ops, player, results)
                    return results
            except Exception:
                pass

    idle_benchmark = get_idle_human_benchmark_player(ops, player)
    idle_money = (
        ops.get_player_money(idle_benchmark)
        if idle_benchmark and not ops.is_player_eliminated(idle_benchmark)
        else None
    )
    idle_benchmark_game = is_idle_human_benchmark_game(ops, player)
    capital_preservation_vs_idle = False
    next_year = current_year + 1
    if first_turn_opener:
        estimated_costs = _inf(5000)
        estimated_costs_next = _inf(5000)
        survival_reserve = _inf(5000)
    elif hasattr(ops, 'estimate_annual_costs_for_player'):
        estimated_costs_next = ops.estimate_annual_costs_for_player(player, next_year, 0)
        estimated_costs = ops.estimate_annual_costs_for_player(player, next_year, extra_workers_estimate=4)
        # Base reserve scales up so AI survives 40+ years on default rules (taxes/maintenance grow)
        if first_calendar_year:
            base_reserve = _inf(10000)  # keep buffer but leave room for first corridor + stations
        elif years_from_start <= 5:
            base_reserve = _inf(18000)
        elif years_from_start <= 10:
            base_reserve = _inf(15000)
        elif years_from_start <= 20:
            base_reserve = _inf(18000)
        else:
            base_reserve = _inf(22000)
        # Street-network / OSM maps: higher costs and longer build; keep more reserve early.
        if preset_ai_uses_street_network(map_preset, game_map) and years_from_start <= 10:
            base_reserve = int(base_reserve * 1.5)
        elif preset_ai_uses_street_network(map_preset, game_map) and years_from_start <= 20:
            base_reserve = int(base_reserve * 1.35)
        from game_presets import AI_RESERVE_COSTS_SHARE_IN_PROFIT, AI_RESERVE_LEVEL
        base_reserve = int(base_reserve * AI_RESERVE_LEVEL)
        # (a company in profit pays its costs from its fares: it need not hold a whole year of them)
        in_profit = float(getattr(player, 'last_year_net', 0) or 0) > 0
        survival_reserve = max(int(estimated_costs * (AI_RESERVE_COSTS_SHARE_IN_PROFIT if in_profit else 1.0)), base_reserve)
    else:
        survival_reserve = (
            (_inf(5000) if first_calendar_year else _inf(8500))
            if years_from_start <= 5
            else (_inf(12000) if years_from_start <= 10 else _inf(20000))
        )
    reserve_mod = rng.uniform(1.20, 1.35)  # Keep more buffer to avoid bankruptcy (40-year survival)
    # Per-player behavioral randomness: each AI has slightly different risk tolerance
    pid = getattr(player, 'player_id', 0)
    reserve_mod += rng.uniform(-0.08, 0.08)  # Same RNG seed per player/turn so consistent within turn
    reserve_mod = max(1.05, min(1.45, reserve_mod))
    reserve = max(survival_reserve, int(survival_reserve * reserve_mod))
    # Early years: cap reserve so AIs still have enough spendable for stations/workers, but don't drain below 2 years' costs
    if years_from_start <= 5 and money > _inf(12000):
        reserve = min(reserve, money - _inf(3000))  # allow spendable so AI can add stations/rent 1 worker
    elif years_from_start <= 5 and money > _inf(6000):
        reserve = min(reserve, money - _inf(2000))
    elif years_from_start <= 5 and money > _inf(2500):
        reserve = min(reserve, money - _inf(1500))
    # Turn 1 with no assets, or random-spawn AI on join year with no line: keep spendable for a first line.
    if (first_calendar_year and not has_assets) or ai_join_first_line_pending:
        min_spendable_first_turn = _inf(4500)
        reserve = min(reserve, max(0, money - min_spendable_first_turn))
    if idle_benchmark_game and years_from_start <= AI_BOOTSTRAP_TURNS and money > _inf(12000):
        reserve = max(reserve, money - min(_inf(12000), int(money * 0.72)))
    elif idle_benchmark_game and years_from_start <= 15 and money > _inf(10000):
        reserve = max(reserve, money - min(_inf(10000), int(money * 0.55)))
    spendable = max(0, money - reserve)
    min_spendable_for_station = _inf(1200) if years_from_start <= 10 else _inf(500)

    try:
        if first_turn_opener:
            summary = {}
        else:
            summary = ops.get_player_financial_summary(player, current_year) if hasattr(ops, 'get_player_financial_summary') else {}
    except Exception:
        summary = {}
    is_losing_money = summary.get('net', 0) < 0
    net_income = int(summary.get('net', 0) or 0)
    # A company losing money puts its cash into lines: no lobbying or marketplace shopping this
    # turn (see _try_lobby / _try_buy_marketplace), and idle workers are let go.
    player._ai_losing_money = bool(is_losing_money)
    if is_losing_money:
        for fired in _ai_fire_idle_workers(ops, player):
            results.append(('fire_workers', fired))
    player_profit = int(summary.get('profit', 0) or 0)
    if player_profit == 0 and ops is not None and hasattr(ops, 'calc_player_profit'):
        try:
            player_profit = int(ops.calc_player_profit(player, int(current_year)) or 0)
        except Exception:
            pass

    # Bankruptcy and loss detection: allow more actions when desperate or losing money
    # (net_income has the year's costs in it: until 28 December 2026 they were counted twice, and companies
    # with years of money left sold the trains of lines about to pay)
    about_to_go_bankrupt = money + 1.5 * min(0, net_income) <= _inf(2000)
    near_term_bankruptcy_risk = _ai_near_term_bankruptcy_risk(
        money, estimated_costs_next, net_income, about_to_go_bankrupt, line_profit=player_profit,
    )
    cash_runway_years = _ai_runway_years(money, estimated_costs_next, net_income, player_profit)
    slow_bleed_long_runway = (
        is_losing_money
        and not near_term_bankruptcy_risk
        and not about_to_go_bankrupt
        and cash_runway_years > float(_AI_BANKRUPTCY_RUNWAY_YEARS)
    )
    public_ta = ops.get_public_ta() if hasattr(ops, 'get_public_ta') else None
    public_ta_active = bool(public_ta and getattr(public_ta, 'established', False))
    if idle_benchmark_game and idle_money is not None and money < idle_money:
        capital_preservation_vs_idle = near_term_bankruptcy_risk or about_to_go_bankrupt
    if sustained_profit_phase and (is_losing_money or had_negative_settled_year):
        is_losing_money = True
        if near_term_bankruptcy_risk:
            reserve_mod = min(1.65, reserve_mod + 0.18)
            reserve = max(survival_reserve, int(survival_reserve * reserve_mod))
            spendable = max(0, money - reserve)
    if slow_bleed_long_runway or (not near_term_bankruptcy_risk and not about_to_go_bankrupt and money > survival_reserve + _inf(1500)):
        aggressive_spend = min(_inf(30000), max(_inf(5000), int(money * 0.58)))
        reserve = min(reserve, max(survival_reserve, money - aggressive_spend))
        spendable = max(0, money - reserve)
    is_wealthy_and_profitable = (
        money >= _inf(_WEALTHY_MONEY_THRESHOLD) and net_income > _inf(2000)
        and (not sustained_profit_phase or net_income > 0)
    )

    # Track early visible network growth: by 1841 each AI should have built/expanded at least twice.
    try:
        build_expand_count = int(getattr(player, "_ai_build_expand_count", 0) or 0)
    except Exception:
        build_expand_count = 0

    def _do_action(name: str, result: dict):
        results.append((name, result))
        nonlocal build_expand_count
        if name == "extend_line" and isinstance(result, dict):
            _ext_ln = result.get('line_name') or result.get('line')
            if _ext_ln:
                _AI_LINE_EXTEND_COUNT[_ext_ln] = _AI_LINE_EXTEND_COUNT.get(_ext_ln, 0) + 1
        if name in ("create_line", "extend_line"):
            build_expand_count += 1
            try:
                player._ai_build_expand_count = int(build_expand_count)
            except Exception:
                pass
            if ops is not None:
                pts = None
                if isinstance(result, dict):
                    pts = result.get('points') or result.get('route')
                if pts and len(pts) >= 2:
                    _ai_append_existing_route_cache(ops, pts)
                else:
                    ops._ai_existing_routes_cache = None
        if name in ("create_line", "extend_line", "add_station", "assign_trainset"):
            try:
                line_name = None
                if isinstance(result, dict):
                    line_name = result.get('line') or result.get('line_name')
                force = {line_name} if name == 'assign_trainset' and line_name else None
                line_filter = [line_name] if line_name and name in ('assign_trainset', 'add_station') else None
                _tune_ai_line_economics_after_build(
                    line_names=line_filter,
                    force_line_names=force,
                )
            except Exception:
                pass
        if name == 'add_station' and isinstance(result, dict):
            ln = result.get('line_name') or result.get('line')
            if ln:
                eng_rent = _try_rent_engineer_for_assignment(
                    ops, player, current_year, _refresh_spendable(), game_map,
                )
                if eng_rent:
                    _do_action('rent_workers', eng_rent)
                assign_result = _ai_try_assign_first_trainset_to_line(ops, player, game_map, ln)
                if assign_result:
                    _do_action('assign_trainset', assign_result)
        if name == 'assign_trainset' and isinstance(result, dict):
            if _turn_ctx.get('route_extend_ok') and _refresh_spendable() > _turn_ctx.get('min_extend_spendable', 0):
                extend_result = _try_extend_line(
                    ops,
                    player,
                    game_map,
                    _refresh_spendable(),
                    current_year,
                    _turn_ctx.get('points_with_pop'),
                    rng=rng,
                    preset=preset,
                    require_profit_when_troubled=_turn_ctx.get('extension_profit_gate', False),
                )
                if extend_result:
                    _do_action('extend_line', extend_result)
        if progress_callback and not (name == 'set_schedule' and isinstance(getattr(ops, '_ai_schedule_plan', None), dict)):
            progress_callback(player.get_name(), _format_ai_action(name, result))

    def _refresh_spendable():
        return max(0, ops.get_player_money(player) - reserve)

    map_lines = game_map.get_lines_by_name() or {}
    any_line_needs_stations = any(
        len(line.get_stations()) < 2
        for ln in player.get_line_names()
        for line in [map_lines.get(ln)]
        if line and hasattr(line, 'get_stations')
    )
    lines_with_one_station = [
        ln for ln in player.get_line_names()
        for line in [map_lines.get(ln)]
        if line and hasattr(line, 'get_stations') and len(line.get_stations()) == 1
    ]
    lines_requiring_extension_for_station = [
        ln
        for ln in player.get_line_names()
        for line in [map_lines.get(ln)]
        if line and _line_needs_extension_before_second_station(ops, ln, line)
    ]
    osm_like_map = _ai_map_uses_street_build(game_map, preset) or bool(
        preset and hasattr(preset, 'get_road_extension_points_from_end')
    )
    force_station_extension_needed = osm_like_map and years_from_start >= 1 and bool(
        lines_requiring_extension_for_station
    )
    has_profitable_line = any(
        ops.calc_line_profit(map_lines.get(ln), current_year) > 0
        for ln in player.get_line_names()
        if map_lines.get(ln)
    )
    has_lines = len(player.get_line_names()) > 0
    build_queue = ops.get_build_queue() if hasattr(ops, 'get_build_queue') else []
    my_line_builds = [b for b in build_queue if b.get('player') == player and b.get('type') in ('line', 'line_extension')]
    my_station_builds = [b for b in build_queue if b.get('player') == player and b.get('type') == 'station']
    has_unfinished_lines = len(my_line_builds) > 0
    # Only a new line still being built holds back the next one (extensions do not).
    has_unfinished_new_lines = any(b.get('type') == 'line' for b in my_line_builds)
    line_build_complete = has_lines and not has_unfinished_lines
    lines_missing_trainsets = [
        ln for ln in player.get_line_names()
        if _line_needs_trainset_assignment(map_lines, ln, ops=ops, player=player)
    ]
    lines_with_two_stations = [
        ln for ln in player.get_line_names()
        if map_lines.get(ln)
        and len((map_lines.get(ln).get_stations() if hasattr(map_lines.get(ln), 'get_stations') else [])) >= 2
    ]
    has_revenue_line = any(
        map_lines.get(ln)
        and len((map_lines.get(ln).get_stations() if hasattr(map_lines.get(ln), 'get_stations') else [])) >= 2
        and len(getattr(map_lines.get(ln), 'vehicles', None) or []) > 0
        and ops.calc_line_profit(map_lines.get(ln), current_year) > 0
        for ln in player.get_line_names()
    )
    profitable_operation = net_income > 0 or player_profit > _inf(800)
    defer_lobby_marketplace = _ai_should_defer_lobby_marketplace(
        years_from_start,
        has_revenue_line,
        has_profitable_line,
        bool(lines_with_two_stations),
    )
    extension_profit_gate = _ai_extension_needs_profit_proof(
        near_term_bankruptcy_risk,
        net_income=net_income,
        line_profit=player_profit,
        has_profitable_line=has_profitable_line,
    )
    can_grow_network = (
        bool(lines_with_two_stations)
        or not any_line_needs_stations
        or bool(lines_requiring_extension_for_station)
        or (line_build_complete and osm_like_map)
    )
    profit_recovery_mode = near_term_bankruptcy_risk or about_to_go_bankrupt
    single_line_growth_until_win = False
    from game_presets import AI_PROFITABILITY_ONSET_MAX_TURN, AI_PROFITABILITY_ONSET_MIN_TURN

    profitability_onset_phase = (
        AI_PROFITABILITY_ONSET_MIN_TURN <= years_from_start <= AI_PROFITABILITY_ONSET_MAX_TURN
    )
    had_any_positive_settled = ai_has_post_bootstrap_profit_win(ops, player)
    profit_stewardship = (near_term_bankruptcy_risk or about_to_go_bankrupt) and had_any_positive_settled
    if profit_stewardship and had_negative_settled_year and money > _inf(8000):
        reserve = min(reserve, max(survival_reserve, money - _inf(6000)))
        spendable = max(0, money - reserve)
    # Street-network maps: once a line earns revenue, invest surplus in extensions/stations instead of hoarding.
    if (
        preset_ai_uses_street_network(map_preset, game_map)
        and years_from_start <= 50
        and has_revenue_line
        and money > _inf(12000)
        and not about_to_go_bankrupt
    ):
        reserve = min(reserve, max(survival_reserve, money - _inf(10000)))
        spendable = max(0, money - reserve)
    if (
        len(player.get_line_names()) > 0
        and lines_with_two_stations
        and not about_to_go_bankrupt
        and not near_term_bankruptcy_risk
        and (has_profitable_line or has_revenue_line)
        and money > _inf(6000)
    ):
        reserve = min(reserve, max(survival_reserve, money - _inf(4500)))
        spendable = max(0, money - reserve)
    if profitable_operation and money > _inf(4000):
        reserve = min(reserve, max(survival_reserve, money - _inf(7000)))
        spendable = max(0, money - reserve)
    elif player_profit > _inf(1500) and money > _inf(3500) and not about_to_go_bankrupt:
        reserve = min(reserve, max(survival_reserve, money - _inf(5000)))
        spendable = max(0, money - reserve)
    if (
        years_from_start > 0
        and len(player.get_line_names()) > 0
        and (has_revenue_line or lines_with_two_stations)
        and not near_term_bankruptcy_risk
        and not about_to_go_bankrupt
        and money > _inf(4000)
    ):
        reserve = min(reserve, max(survival_reserve, money - _inf(5000)))
        spendable = max(0, money - reserve)
    # Maintenance mode only when bankruptcy is imminent and still losing money.
    sustained_profit_maintenance = (
        (near_term_bankruptcy_risk or about_to_go_bankrupt)
        and has_revenue_line
        and not lines_missing_trainsets
        and net_income < 0
    )
    if capital_preservation_vs_idle and money > _inf(8000):
        reserve = max(reserve, int(money * 0.55))
        spendable = max(0, money - reserve)

    # Early survival: carrying 3 starter trainsets is expensive before lines are profitable.
    # Sell unneeded unassigned trainsets early to reduce annual maintenance burn.
    if (
        early_growth
        and hasattr(ops, 'sell_trainset_for_half_price')
        and not _turn_time_exceeded()
        and not ((first_calendar_year or ai_join_first_line_pending) and len(player.get_line_names()) == 0)
    ):
        keep_total_trainsets = max(
            2 if has_profitable_line else 1,
            len(lines_with_two_stations),
        )
        if capital_preservation_vs_idle:
            keep_total_trainsets = min(keep_total_trainsets, 1)
        elif years_from_start <= AI_BOOTSTRAP_TURNS:
            keep_total_trainsets = max(keep_total_trainsets, len(player.get_trainsets() or []), 3)
        elif sustained_profit_phase and lines_missing_trainsets:
            keep_total_trainsets = max(keep_total_trainsets, len(lines_with_two_stations), 1)
        while not _turn_time_exceeded() and len(player.get_trainsets() or []) > keep_total_trainsets:
            unassigned_now = list(ops.get_unassigned_trainsets(player) or [])
            if not unassigned_now:
                break
            try:
                sell_result = ops.submit_move(player, 'sell_trainset', trainset=unassigned_now[0])
                if sell_result and sell_result.get('sale_price', 0) > 0:
                    _do_action('sell_trainset', sell_result)
                else:
                    break
            except Exception:
                break
    # When profitable in early years, allow 3000 spendable for extension (more revenue = survival)
    if years_from_start <= 10 and has_profitable_line and money > _inf(5000):
        reserve = min(reserve, money - _inf(3000))
    # Line has 2+ stations but no trainsets assigned -> we need to buy/assign to earn (critical for survival)
    has_line_ready_for_trainset = bool(lines_missing_trainsets)
    min_extend_spendable = _inf(1000) if years_from_start <= 15 else _inf(400)
    if force_station_extension_needed and years_from_start <= 22:
        # Allow a cheaper "unlock extension" so short OSM lines can become station-viable.
        min_extend_spendable = min(min_extend_spendable, _inf(500))
    if lines_requiring_extension_for_station and osm_like_map and years_from_start <= 22:
        min_extend_spendable = min(min_extend_spendable, _inf(450))
    if line_build_complete and osm_like_map and spendable > min(min_extend_spendable, _inf(400)):
        min_extend_spendable = min(min_extend_spendable, _inf(400))

    def _ai_keep_worker_salaries_safe():
        if _turn_time_exceeded():
            return
        _ai_apply_worker_strike_prevention(ops, player, current_year, _do_action)

    _ai_keep_worker_salaries_safe()
    surplus_cash_expand = (
        _ai_surplus_cash_should_expand(ops, player, money, sustained_profit_phase)
        and not about_to_go_bankrupt
        and (
            not near_term_bankruptcy_risk
            or profitable_operation
            or has_profitable_line
        )
    )
    if surplus_cash_expand:
        starting_ref = _ai_starting_money_reference(ops)
        target_spend = min(_inf(30000), max(_inf(6000), int((money - starting_ref) * 0.6)))
        target_spend = min(target_spend, money - _inf(600))
        if target_spend >= min_extend_spendable:
            reserve = min(reserve, max(0, money - target_spend))
            spendable = max(0, money - reserve)

    # Fallback OSM opener after queue snapshot (retries when early fast-path did not queue a line).
    if _ai_needs_first_turn_line(
        ops, player,
        first_calendar_year=first_calendar_year,
        ai_join_first_line_pending=ai_join_first_line_pending,
    ) and not any(a == 'create_line' for a, _ in results):
        try:
            direct = _try_force_first_turn_line_build(
                ops, player, game_map, current_year, rng, preset,
                existing_routes=opener_overlap_routes,
            )
            if _ai_line_create_result_ok(direct):
                _ai_mark_first_year_opener_attempted(ops)
                _do_action('create_line', direct)
                for line in _ai_open_more_early_lines(ops, player, game_map, current_year, rng, preset):
                    _do_action('create_line', line)
                validate_ai_turn_results(ops, player, results)
                return results
        except Exception:
            pass

    _skip_first_turn_osm_discretionary = (
        first_turn_opener
        and _ai_map_uses_street_build(game_map, preset)
        and len(player.get_line_names()) == 0
        and not my_line_builds
        and not any(a == 'create_line' for a, _ in results)
    )

    # Cache population points once per turn (expensive on large maps).
    # Delayed until after the first-turn OSM fast-path so multi-AI openers on street maps do not time out.
    if points_with_pop is None and not _turn_time_exceeded() and not _skip_first_turn_osm_discretionary:
        pop_cap = _MAX_BUILD_CANDIDATES
        if _ai_turn_time_low(ops, 30.0):
            pop_cap = min(pop_cap, 10)
        if game_map and getattr(game_map, 'population', None):
            if len(game_map.population) > 5000:
                pop_cap = min(pop_cap, 16)
        points_with_pop = _get_population_points_sorted_by_population(
            game_map, max_points=max(_MAX_EXTEND_POINTS, pop_cap)
        )

    def _try_revenue_bootstrap() -> Optional[tuple]:
        """Assign stock and open stations before lobby/marketplace spend when a line can earn."""
        spend = _refresh_spendable()
        lines = player.get_line_names()
        if not lines:
            return None
        ops_map = game_map.get_lines_by_name() or {}
        lines_needing_trainset = [
            ln for ln in lines
            if _line_needs_trainset_assignment(ops_map, ln, ops=ops, player=player)
        ]
        if sustained_profit_phase and has_revenue_line and not lines_needing_trainset:
            return None
        if not lines_needing_trainset and years_from_start > 12 and has_profitable_line and not is_losing_money:
            return None
        if lines_needing_trainset and spend >= _inf(300):
            assign_action = _try_assign_trainsets_for_ready_lines(
                ops, player, game_map, current_year, spend, min_spendable_for_station, results=results,
            )
            if assign_action:
                return assign_action
        if lines_needing_trainset and not (ops.get_unassigned_trainsets(player) or []):
            buy = _try_buy_marketplace(
                ops,
                player,
                current_year,
                spend,
                focus,
                rng=rng,
                allow_rolling_stock=True,
            )
            if buy:
                return ('buy', buy)
        if any_line_needs_stations and spend >= _inf(500):
            lines_with_station_count = []
            for ln in lines:
                line = ops_map.get(ln)
                if not line:
                    continue
                stations = line.get_stations() if hasattr(line, 'get_stations') else []
                lines_with_station_count.append((ln, line, len(stations)))
            lines_with_station_count.sort(key=lambda x: x[2])
            for line_name, line, station_count in lines_with_station_count:
                if station_count >= 2:
                    continue
                min_spacing = _get_ai_station_spacing(line_name=line_name, line=line)
                pt = _pick_station_point(ops, game_map, line_name, line, points_with_pop, set(), min_spacing=min_spacing, player=player)
                if pt:
                    name = _generate_ai_station_name(ops, game_map, pt[0], pt[1], current_year, line_name=line_name)
                    r = _try_ai_add_station(ops, player, line_name, name, pt[0], pt[1])
                    if r:
                        r['line_name'] = line_name
                        r['station_name'] = name
                        r['point'] = (pt[0], pt[1])
                        return ('add_station', r)
        if my_line_builds and spend > min_spendable_for_station:
            rent_result = _try_rent_workers(ops, player, current_year, spend)
            if rent_result:
                return ('rent_workers', rent_result)
        return None

    # OSM maps: ensure we can afford renting enough construction workers to finish early builds
    # (otherwise lines/stations can take too long to complete => no profit by early turns).
    _osm_early_build = preset_ai_uses_street_network(map_preset, game_map)
    if has_unfinished_lines and _osm_early_build and years_from_start <= 10:
        try:
            from worker import CONSTRUCTION_WORKER
            need_qty = max(0, 2 - player.get_construction_worker_count())
            if need_qty > 0 and hasattr(ops, 'calculate_worker_rental_cost'):
                need_cost = ops.calculate_worker_rental_cost(CONSTRUCTION_WORKER, need_qty, current_year)
                reserve = min(reserve, max(0, money - (need_cost + _inf(800))))
                spendable = max(0, money - reserve)
        except Exception:
            pass
    # While waiting for first line to complete, keep reserve for survival — but early-growth window needs spendable for workers.
    if years_from_start <= 4 and my_line_builds and not has_profitable_line and money > _inf(15000):
        if early_growth:
            reserve = min(reserve, max(survival_reserve, money - _inf(5500)))
        else:
            reserve = max(reserve, min(money, _inf(22000)))
        spendable = max(0, money - reserve)
    def _maybe_fire_workers_cost_benefit(large_cut: bool = True) -> Optional[dict]:
        """Fire workers only when the savings materially outweigh near-term operational risk.
        Returns successful fire result or None."""
        if not (hasattr(ops, "fire_workers") and hasattr(ops, "get_max_fireable_workers")):
            return None
        try:
            from worker import CONSTRUCTION_WORKER, ENGINEER, LAWYER
        except Exception:
            return None
        rentals = getattr(player, "worker_rentals", {}) or {}
        if not rentals:
            return None
        best = None  # (score, worker_name, qty_to_fire)
        assigned_trainsets = int(ops.get_player_assigned_trainsets_count(player) if hasattr(ops, "get_player_assigned_trainsets_count") else 0)
        for wtype in (CONSTRUCTION_WORKER, ENGINEER, LAWYER):   # (maintenance workers draw no yearly pay)
            rental = rentals.get(wtype.name)
            qty = int(getattr(rental, "quantity", 0) or 0)
            if qty <= 0:
                continue
            max_fireable = int(ops.get_max_fireable_workers(player, wtype.name) or 0)
            if max_fireable <= 0:
                continue
            # Minimum useful quantity to keep for near-term operations.
            if wtype.name == CONSTRUCTION_WORKER.name:
                if sustained_profit_phase and not my_line_builds:
                    keep_qty = 0
                else:
                    keep_qty = 2 if my_line_builds else (1 if (years_from_start <= 6 and not has_profitable_line) else 0)
            elif wtype.name == ENGINEER.name:
                if single_line_growth_until_win:
                    keep_qty = min(assigned_trainsets, 1)
                elif net_income < -1500 and money < 20000:
                    # Deep-loss guard: preserve the company over continuous negative burn, but
                    # every completed line keeps running (one train each keeps its engineer).
                    from vehicle import Trainset as _TS
                    _lines_d = game_map.get_lines_by_name() if game_map is not None else {}
                    keep_qty = sum(
                        1 for _ln in (player.get_line_names() or [])
                        if any(isinstance(_v, _TS) for _v in (getattr(_lines_d.get(_ln), 'vehicles', None) or []))
                    )
                else:
                    keep_qty = max(assigned_trainsets, 1 if has_line_ready_for_trainset else 0)
            else:  # Lawyer
                keep_qty = 0
            surplus = max(0, qty - keep_qty)
            if surplus <= 0:
                continue
            qty_to_fire = max(1, int(surplus * (0.70 if large_cut else 0.35)))
            qty_to_fire = min(qty_to_fire, max_fireable)
            if qty_to_fire <= 0:
                continue
            yearly_save = int(wtype.get_yearly_cost(current_year, rental.get_salary_multiplier()) * qty_to_fire)
            # Simple risk penalty tuned per worker type; fire only when savings are convincingly better.
            risk_penalty = 0
            if (
                wtype.name == CONSTRUCTION_WORKER.name
                and years_from_start <= 6
                and not has_profitable_line
                and not sustained_profit_phase
            ):
                risk_penalty = yearly_save  # keep builders during fragile bootstrap years
            elif wtype.name == ENGINEER.name and has_line_ready_for_trainset:
                risk_penalty = yearly_save
            score = yearly_save - risk_penalty
            if score <= 0:
                continue
            cand = (score, wtype.name, qty_to_fire)
            if best is None or cand[0] > best[0]:
                best = cand
        if not best:
            return None
        _score, worker_name, qty_to_fire = best
        try:
            r = ops.submit_move(player, 'fire_workers', worker_type_name=worker_name, quantity=qty_to_fire)
            return r if r.get("success") else None
        except Exception:
            return None

    # When workers are currently underutilized, perform a cost/benefit review and fire a large fraction
    # of one worker type when savings clearly outweigh risk.
    if (
        profit_stewardship
        and had_negative_settled_year
        and len(player.get_line_names()) > 0
        and not my_line_builds
        and near_term_bankruptcy_risk
    ):
        fire_eval = _maybe_fire_workers_cost_benefit(large_cut=True)
        if fire_eval:
            _do_action("fire_workers", fire_eval)
    if (
        near_term_bankruptcy_risk
        and not my_line_builds
        and len(player.get_line_names()) > 0
    ):
        fire_eval = _maybe_fire_workers_cost_benefit(large_cut=True)
        if fire_eval:
            _do_action("fire_workers", fire_eval)
    # No completed lines and nothing in the build queue: survival reserve can consume almost all cash
    # (high estimate_annual_costs vs modest balance), leaving spendable=0. Then the no-lines build phase
    # never runs and the AI idles on ai_minimum_turn / sell paths. Non-desperate AIs must keep spendable
    # to start at least one new line (desperate AIs use merge/sell first — do not relax here).
    if (
        len(player.get_line_names()) == 0
        and not my_line_builds
        and hasattr(ops, 'is_player_eliminated')
        and not ops.is_player_eliminated(player)
        and hasattr(ops, 'is_player_desperate')
        and not ops.is_player_desperate(player)
        and money >= _inf(600)
    ):
        target_spend = min(_inf(8000), max(_inf(1800), int(money * 0.42)))
        target_spend = min(target_spend, money - _inf(350))
        if target_spend >= _inf(500) and money >= target_spend + _inf(200):
            reserve = min(reserve, max(0, money - target_spend))
        spendable = max(0, money - reserve)
    if force_station_extension_needed and years_from_start <= 22 and money > _inf(4500):
        # Keep enough liquid cash to fund one practical extension instead of idling with a 1-station line.
        reserve = min(reserve, max(0, money - _inf(7000)))
        spendable = max(0, money - reserve)
    force_extend_ok = (
        force_station_extension_needed
        and spendable > min_extend_spendable
        and money > _inf(2500)
    )
    extend_ok = force_extend_ok or (
        spendable > min_extend_spendable
        and can_grow_network
        and (
            profitable_operation
            or has_profitable_line
            or not (near_term_bankruptcy_risk or about_to_go_bankrupt)
        )
        and bool(player.get_line_names() or first_calendar_year or ai_join_first_line_pending)
    )
    osm_route_extend_unlock = (
        osm_like_map
        and bool(lines_requiring_extension_for_station)
        and years_from_start <= 22
        and money > _inf(3000)
    )
    route_extend_ok = extend_ok or (
        osm_route_extend_unlock
        and spendable > min(min_extend_spendable, _inf(400))
    )
    # Once initial line construction finishes, OSM AIs should extend along neighboring streets.
    post_first_turn_osm_extend = (
        years_from_start >= 1
        and osm_like_map
        and line_build_complete
        and spendable > min_extend_spendable
        and (not near_term_bankruptcy_risk or is_losing_money)
    )
    if post_first_turn_osm_extend:
        route_extend_ok = True
    post_first_year_extend = (
        years_from_start >= 1
        and has_lines
        and line_build_complete
        and spendable > min(min_extend_spendable, _inf(400))
        and (not near_term_bankruptcy_risk or has_profitable_line or is_losing_money)
    )
    if post_first_year_extend:
        route_extend_ok = True
        min_extend_spendable = min(min_extend_spendable, _inf(350))
    if is_losing_money and not about_to_go_bankrupt:
        extension_profit_gate = False
        if spendable > min(min_extend_spendable, _inf(350)):
            route_extend_ok = True
            extend_ok = True
        if money > survival_reserve + _inf(1500):
            reserve = min(reserve, max(survival_reserve, money - _inf(9000)))
            spendable = max(0, money - reserve)
    if profitable_operation and bool(player.get_line_names()) and spendable > min(min_extend_spendable, _inf(350)):
        route_extend_ok = True
        min_extend_spendable = min(min_extend_spendable, _inf(350))
    if line_build_complete and has_lines and spendable > min(min_extend_spendable, _inf(250)):
        route_extend_ok = True
        extend_ok = True
    if surplus_cash_expand and spendable > min(min_extend_spendable, _inf(250)):
        route_extend_ok = True
    _turn_ctx['route_extend_ok'] = route_extend_ok
    _turn_ctx['min_extend_spendable'] = min_extend_spendable
    _turn_ctx['extension_profit_gate'] = extension_profit_gate
    _turn_ctx['points_with_pop'] = points_with_pop
    if preset_ai_uses_street_network(map_preset, game_map):
        build_chance = (
            AI_SECOND_LINE_BUILD_CHANCE_MIN
            + rng.random() * (AI_SECOND_LINE_BUILD_CHANCE_MAX - AI_SECOND_LINE_BUILD_CHANCE_MIN)
        )
        build_chance = min(0.92, build_chance + 0.22)
    else:
        build_chance = 0.28 + rng.random() * 0.35
    if focus == 'line_expansion':
        build_chance = min(0.85, build_chance + 0.12)
    if has_profitable_line or player_profit > _inf(1200):
        build_chance = min(0.95, build_chance + 0.22)
    redirected_target_waiting = bool(_AI_REDIRECTED_TARGETS.get(id(player)))
    wants_new_line = (first_calendar_year or not has_assets or ai_join_first_line_pending) or (
        not has_unfinished_new_lines
        and not lines_missing_trainsets
        and has_assets
        and spendable > _inf(1500)
        and (profitable_operation or not (near_term_bankruptcy_risk or about_to_go_bankrupt))
        and (has_revenue_line or has_profitable_line or years_from_start >= 2 or osm_like_map)
        and (redirected_target_waiting or rng.random() < build_chance)
    )
    if profit_recovery_mode and lines_missing_trainsets:
        wants_new_line = bool(first_calendar_year or not has_assets or ai_join_first_line_pending)
    if lines_with_one_station and not (first_calendar_year or ai_join_first_line_pending):
        wants_new_line = False
    if any_line_needs_stations and has_assets and not (first_calendar_year or ai_join_first_line_pending):
        wants_new_line = False
    if has_lines and route_extend_ok and spendable > min_extend_spendable and not (first_calendar_year or ai_join_first_line_pending):
        pass  # prefer extend/station in action1 before discretionary new lines
    max_build_cost = spendable
    if surplus_cash_expand and not has_unfinished_new_lines:
        wants_new_line = True
        if any_line_needs_stations and not lines_requiring_extension_for_station:
            wants_new_line = False
    max_build_cost = spendable
    if years_from_start <= 10 and (first_calendar_year or not has_assets or ai_join_first_line_pending):
        cap = _inf(5000) if years_from_start == 0 else max(_inf(4000), int(money * 0.18))
        if idle_benchmark_game and years_from_start <= AI_BOOTSTRAP_TURNS:
            cap = min(cap, _inf(4500) if years_from_start == 0 else _inf(3500))
        max_build_cost = min(spendable, cap)
    base_min_marketplace = _inf(12000) if years_from_start <= 10 else _inf(5000)
    min_marketplace = max(_inf(2000), int(base_min_marketplace * rng.uniform(0.8, 1.2)))
    _CORE_NETWORK_ACTIONS = frozenset(('create_line', 'extend_line', 'add_station'))

    def _took_core_network_action() -> bool:
        return any(a in _CORE_NETWORK_ACTIONS for a, _ in results)

    def _can_discretionary_extend() -> bool:
        if line_build_complete and player.get_line_names():
            return True
        return _ai_network_revenue_ready(map_lines, player, ops)

    _ext_state = {'failed': False}

    def _unextended_lines() -> list:
        """Own lines with 2+ stations (built or queued) that have never been extended."""
        out = []
        for ln in player.get_line_names():
            if _AI_LINE_EXTEND_COUNT.get(ln, 0) > 0 or not map_lines.get(ln):
                continue
            if _ai_count_line_stations(ops, player, ln) >= 2:
                out.append(ln)
        return out

    from ai_specialties import PROFILES as _SPEC_PROFILES
    _spec_extensions = (_SPEC_PROFILES.get(_AI_TURN_SPECIALTY or '') or {}).get('extensions_before_new_line')
    extensions_before_new_line = (
        AI_EXTENSIONS_PER_LINE_BEFORE_NEW_LINE if _spec_extensions is None else int(_spec_extensions)
    )

    def _new_line_ok() -> bool:
        """New lines wait until existing lines were extended (or extension was tried and failed).
        Specialties that favour many lines (express buses) open new lines straight away."""
        if first_calendar_year or ai_join_first_line_pending or not player.get_line_names():
            return True
        if _ai_specialty_line_limit_reached(ops, player):
            return False  # e.g. commuter rail: a few long lines, then more capacity, not more lines
        if extensions_before_new_line <= 0:
            return True
        return _ext_state['failed'] or not _unextended_lines()

    def _new_line_before_more_extensions() -> bool:
        if _AI_REDIRECTED_TARGETS.get(id(player)):
            return True
        own = [ln for ln in player.get_line_names() if map_lines.get(ln)]
        return bool(own) and all(
            _AI_LINE_EXTEND_COUNT.get(ln, 0) >= extensions_before_new_line for ln in own
        )

    def _try_extension_before_new_line():
        """Extend a never-extended line before any new line is opened."""
        pending = _unextended_lines()
        if not pending or _ext_state['failed'] or extensions_before_new_line <= 0:
            return None
        spend_now = _refresh_spendable()
        if spend_now > min(min_extend_spendable, _inf(400)):
            res = _try_extend_line(
                ops, player, game_map, spend_now, current_year, points_with_pop,
                rng=rng, preset=preset, line_names_priority=pending,
            )
            if res:
                return ('extend_line', res)
        _ext_state['failed'] = True  # nothing extendable/affordable now: new lines may proceed
        return None

    def _try_action1_build_extend_station():
        """Action 1: Build, extend, or add station. Returns (name, result) or None.
        Priority: (1) first line on turn 1, (2) stations, (3) assign trainset + schedule when 2 built stations,
        (4) extend existing lines, (5) new lines."""
        spend = _refresh_spendable()
        lines = player.get_line_names()
        # Only build first line on turn 1 when we have no line in queue yet (use current queue, not start-of-turn snapshot)
        _queue = ops.get_build_queue() if hasattr(ops, 'get_build_queue') else []
        _my_builds_now = [b for b in _queue if b.get('player') == player and b.get('type') in ('line', 'line_extension')]
        # First line: first calendar year with no queue build, or no assets at all, or no lines *and* nothing queued.
        # If len(lines)==0 but we already queued a line this turn, do not queue another.
        is_first_or_no_assets = (
            (first_calendar_year and not _my_builds_now) or
            not (lines or player.get_trainsets()) or
            (len(lines) == 0 and not _my_builds_now)
        )
        # First turn: all AIs must build one line regardless of finances (game year 1 or join-year spawn).
        if is_first_or_no_assets and (spend > 0 or first_calendar_year or ai_join_first_line_pending):
            if first_calendar_year or ai_join_first_line_pending:
                first_build_cap = min(max(spend, _inf(3500)), _inf(60000) if _ai_map_uses_street_build(game_map, preset) else _inf(8000))
                build_result = _try_ai_two_point_line_build(
                    ops, player, game_map, first_build_cap, current_year, rng, preset,
                    existing_routes=existing_routes, points_with_pop=points_with_pop,
                    relaxed=True,
                )
            else:
                _osm_first_turn = _ai_map_uses_street_build(game_map, preset)
                if _osm_first_turn:
                    first_build_cap = min(spend, _inf(60000))
                else:
                    first_build_cap = min(spend, _inf(5000))
                build_result = _try_build_line(
                    ops, player, game_map, first_build_cap, current_year, points_with_pop,
                    rng=rng, existing_routes=existing_routes, preset=preset,
                )
            if _ai_line_create_result_ok(build_result):
                return ('create_line', build_result)
        # When we have lines under construction but no completed lines with 2 stations, rent construction worker first (survival)
        if my_line_builds and spend > min_spendable_for_station:
            rent_result = _try_rent_workers(ops, player, current_year, spend)
            if rent_result:
                return ('rent_workers', rent_result)
        # Lines need 2 stations to earn profit - add stations before extending or building new lines.
        if lines and spend >= _inf(500):
            lines_with_station_count = []
            for ln in lines:
                line = map_lines.get(ln)
                if not line:
                    continue
                stations = line.get_stations() if hasattr(line, 'get_stations') else []
                lines_with_station_count.append((ln, line, len(stations)))
            lines_with_station_count.sort(key=lambda x: x[2])
            for line_name, line, station_count in lines_with_station_count:
                if station_count >= 2:
                    continue
                exclude_pts = set()
                min_spacing = _get_ai_station_spacing(line_name=line_name, line=line)
                pt = _pick_station_point(ops, game_map, line_name, line, points_with_pop, exclude_pts, min_spacing=min_spacing, player=player)
                if pt:
                    name = _generate_ai_station_name(ops, game_map, pt[0], pt[1], current_year, line_name=line_name)
                    r = _try_ai_add_station(ops, player, line_name, name, pt[0], pt[1])
                    if r:
                        r['line_name'] = line_name
                        r['station_name'] = name
                        r['point'] = (pt[0], pt[1])
                        return ('add_station', r)
            rescue = _try_ai_abandon_stuck_understationed_lines(
                ops, player, game_map, map_lines, points_with_pop, current_year,
                spendable=spend, rng=rng, preset=preset, existing_routes=existing_routes,
            )
            if rescue:
                return rescue
        assign_action = _try_assign_trainsets_for_ready_lines(
            ops, player, game_map, current_year, spend, min_spendable_for_station, results=results,
        )
        if assign_action:
            return assign_action
        # Too short for second station at required spacing: extend onto a neighboring street first.
        if lines and spend > min_extend_spendable and lines_requiring_extension_for_station:
            if route_extend_ok:
                spend = _refresh_spendable()
                extend_result = _try_extend_line(
                    ops, player, game_map, spend, current_year, points_with_pop,
                    rng=rng, preset=preset, line_names_priority=lines_requiring_extension_for_station,
                )
                if extend_result:
                    return ('extend_line', extend_result)
        # A new line comes before yet another extension when an extension was turned down
        # for running back on its line (that target needs its own line), or when every
        # line has already been extended a few times.
        if (
            wants_new_line and _new_line_ok() and _new_line_before_more_extensions()
            and not (first_calendar_year or ai_join_first_line_pending)
        ):
            spend = _refresh_spendable()
            max_cost = min(max_build_cost, spend)
            if max_cost > min_spendable_for_station:
                build_result = _try_build_line(
                    ops, player, game_map, max_cost, current_year, points_with_pop,
                    rng=rng, existing_routes=existing_routes, preset=preset,
                )
                if _ai_line_create_result_ok(build_result):
                    return ('create_line', build_result)
        if route_extend_ok and _can_discretionary_extend() and not (profit_recovery_mode and lines_missing_trainsets and near_term_bankruptcy_risk):
            spend = _refresh_spendable()
            if spend > min_extend_spendable:
                extend_result = _try_extend_line(
                    ops,
                    player,
                    game_map,
                    spend,
                    current_year,
                    points_with_pop,
                    rng=rng,
                    preset=preset,
                    require_profit_when_troubled=extension_profit_gate,
                )
                if extend_result:
                    return ('extend_line', extend_result)
        if wants_new_line and not (first_calendar_year or ai_join_first_line_pending):
            pre_ext = _try_extension_before_new_line()
            if pre_ext:
                return pre_ext
        # On turn 1 / join year, do not build a second line (we already have one in queue; need money for workers)
        if wants_new_line and _new_line_ok() and not ((first_calendar_year or ai_join_first_line_pending) and _my_builds_now) and spend > min_spendable_for_station:
            spend = _refresh_spendable()
            max_cost = min(max_build_cost, spend)
            if max_cost > min_spendable_for_station:
                build_result = _try_build_line(ops, player, game_map, max_cost, current_year, points_with_pop, rng=rng, existing_routes=existing_routes, preset=preset)
                if _ai_line_create_result_ok(build_result):
                    return ('create_line', build_result)
        return None

    def _try_action2_focus():
        """Action 2: Focus - lobby, marketplace, or extend per ai_focus once the player has a line network."""
        if not has_lines and not my_line_builds:
            return None
        spend = _refresh_spendable()
        # Grow the network after lines can earn (trainsets assigned); never extend ahead of revenue setup.
        if (
            has_lines
            and route_extend_ok
            and _can_discretionary_extend()
            and spend > min_extend_spendable
            and not lines_missing_trainsets
        ):
            extend_result = _try_extend_line(
                ops,
                player,
                game_map,
                spend,
                current_year,
                points_with_pop,
                rng=rng,
                preset=preset,
                require_profit_when_troubled=extension_profit_gate,
            )
            if extend_result:
                return ('extend_line', extend_result)
        if sustained_profit_maintenance and focus not in ('lobbying', 'marketplace', 'line_expansion', 'balanced'):
            return None
        lobby_income_ok = net_income > 0 or (
            focus == 'lobbying'
            and years_from_start >= 3
            and (net_income > -_inf(3500) or (is_losing_money and not near_term_bankruptcy_risk))
        )
        if (
            focus == 'lobbying'
            and spend > _inf(1200)
            and lobby_income_ok
            and (has_profitable_line or years_from_start >= 3)
            and not (profit_stewardship and had_negative_settled_year)
            and not defer_lobby_marketplace
        ):
            lawsuit_result = _try_file_lawsuit(ops, player, rng, focus='lobbying')
            if lawsuit_result:
                return ('file_lawsuit', lawsuit_result)
            lobby_result = _try_lobby(ops, player, spend, focus='lobbying', rng=rng)
            if lobby_result:
                return ('lobby', lobby_result)
        # Allow buy when profitable or when we need a trainset to get first profit (survival)
        min_buy = min_marketplace if has_profitable_line else max(_inf(2000), min_marketplace // 2)
        if focus == 'marketplace':
            min_buy = max(_inf(1200), int(min_buy * 0.55))
        buy_income_ok = net_income > 0 or (
            focus == 'marketplace'
            and years_from_start >= 3
            and (net_income > -_inf(5000) or (is_losing_money and not near_term_bankruptcy_risk))
        )
        if (
            has_lines
            and has_assets
            and spend > min_buy
            and buy_income_ok
            and not (profit_stewardship and had_negative_settled_year and not lines_missing_trainsets)
            and not defer_lobby_marketplace
        ):
            buy_result = _try_buy_marketplace(ops, player, current_year, spend, focus, rng=rng)
            if buy_result:
                return ('buy', buy_result)
        # Balanced AIs lobby sometimes so focus is visible in play, not only marketplace specialists.
        if (
            focus == 'balanced'
            and has_profitable_line
            and spend > _inf(4000)
            and net_income > 0
            and rng.random() < 0.42
            and not defer_lobby_marketplace
        ):
            lobby_result = _try_lobby(ops, player, spend, focus='balanced', rng=rng)
            if lobby_result:
                return ('lobby', lobby_result)
        if focus == 'line_expansion' and wants_new_line and _new_line_ok() and spend > min_spendable_for_station:
            lines = player.get_line_names()
            if lines and spend >= _inf(500):
                for ln in lines:
                    line = map_lines.get(ln)
                    if not line:
                        continue
                    stations = line.get_stations() if hasattr(line, 'get_stations') else []
                    if len(stations) >= 2:
                        continue
                    min_spacing = _get_ai_station_spacing(line_name=ln, line=line)
                    pt = _pick_station_point(
                        ops, game_map, ln, line, points_with_pop, set(),
                        min_spacing=min_spacing, player=player,
                    )
                    if pt:
                        name = _generate_ai_station_name(
                            ops, game_map, pt[0], pt[1], current_year, line_name=ln,
                        )
                        r = _try_ai_add_station(ops, player, ln, name, pt[0], pt[1])
                        if r:
                            r['line_name'] = ln
                            r['station_name'] = name
                            r['point'] = (pt[0], pt[1])
                            return ('add_station', r)
            if route_extend_ok and _can_discretionary_extend() and spend > min_extend_spendable:
                extend_result = _try_extend_line(
                    ops, player, game_map, spend, current_year, points_with_pop,
                    rng=rng, preset=preset,
                    line_names_priority=lines_requiring_extension_for_station,
                    require_profit_when_troubled=extension_profit_gate,
                )
                if extend_result:
                    return ('extend_line', extend_result)
            max_cost = min(max_build_cost, spend)
            if max_cost > min_spendable_for_station:
                build_result = _try_build_line(
                    ops, player, game_map, max_cost, current_year, points_with_pop,
                    rng=rng, existing_routes=existing_routes, preset=preset,
                )
                if _ai_line_create_result_ok(build_result):
                    return ('create_line', build_result)
        return None

    def _try_action3_situational():
        """Action 3: Situational - add station / assign first (survival), then rent, buy, extend, build. Defer marketplace until profitable."""
        spend = _refresh_spendable()
        lines = player.get_line_names()
        if lines and spend > min_extend_spendable and lines_requiring_extension_for_station:
            if route_extend_ok:
                spend = _refresh_spendable()
                extend_result = _try_extend_line(
                    ops, player, game_map, spend, current_year, points_with_pop,
                    rng=rng, preset=preset, line_names_priority=lines_requiring_extension_for_station,
                    require_profit_when_troubled=extension_profit_gate,
                )
                if extend_result:
                    return ('extend_line', extend_result)
        # Survival: add stations and assign trainset before spending on rent (so line can earn revenue)
        if lines and spend >= _inf(500):
            lines_with_station_count = []
            for ln in lines:
                line = map_lines.get(ln)
                if not line:
                    continue
                stations = line.get_stations() if hasattr(line, 'get_stations') else []
                lines_with_station_count.append((ln, line, len(stations)))
            lines_with_station_count.sort(key=lambda x: x[2])
            for line_name, line, station_count in lines_with_station_count:
                if station_count >= 2:
                    continue
                min_spacing = _get_ai_station_spacing(line_name=line_name, line=line)
                pt = _pick_station_point(ops, game_map, line_name, line, points_with_pop, set(), min_spacing=min_spacing, player=player)
                if pt:
                    name = _generate_ai_station_name(ops, game_map, pt[0], pt[1], current_year, line_name=line_name)
                    r = _try_ai_add_station(ops, player, line_name, name, pt[0], pt[1])
                    if r:
                        r['line_name'] = line_name
                        r['station_name'] = name
                        r['point'] = (pt[0], pt[1])
                        return ('add_station', r)
            rescue = _try_ai_abandon_stuck_understationed_lines(
                ops, player, game_map, map_lines, points_with_pop, current_year,
                spendable=spend, rng=rng, preset=preset, existing_routes=existing_routes,
            )
            if rescue:
                return rescue
        # Assign trainsets only to lines with 2+ stations; need at least 1 engineer or trainset gets unassigned at year advance
        unassigned = ops.get_unassigned_trainsets(player)
        # (Rail lines only: a trainset cannot run on a bus or ferry line.)
        lines_with_stations = [ln for ln in lines if map_lines.get(ln) and not _line_is_bus(map_lines.get(ln))
                               and not _line_is_ferry(map_lines.get(ln))
                               and len((map_lines.get(ln).get_stations() if hasattr(map_lines.get(ln), 'get_stations') else [])) >= 2]
        if unassigned and lines_with_stations and not any(r[0] == 'assign_trainset' for r in results):
            eng = int(player.get_engineer_count() or 0)
            asg = int(ops.get_player_assigned_trainsets_count(player) if hasattr(ops, 'get_player_assigned_trainsets_count') else 0)
            skip_discretionary_assign = (
                early_growth and net_income < 0 and asg >= 1 and not lines_missing_trainsets and not profitability_onset_phase
            )
            if not skip_discretionary_assign:
                if sustained_profit_phase and lines_missing_trainsets and asg >= eng:
                    spend = _refresh_spendable()
                    if spend > min_spendable_for_station:
                        rent_result = _try_rent_engineer_for_assignment(
                            ops, player, current_year, spend, game_map,
                        )
                        if rent_result:
                            return ('rent_workers', rent_result)
                if asg >= eng:
                    if spend > min_spendable_for_station:
                        rent_result = _try_rent_engineer_for_assignment(
                            ops, player, current_year, spend, game_map,
                        )
                        if rent_result:
                            return ('rent_workers', rent_result)
                else:
                    ts = unassigned[0]
                    best_line = _pick_best_line_for_trainset(ops, player, ts, lines_with_stations)
                    if best_line:
                        try:
                            _ai_assign_move(ops, player, 'trainset', trainset=ts, line_name=best_line)
                            return ('assign_trainset', {'line': best_line})
                        except Exception:
                            pass
        # Turn 1 with no line queued: do not rent workers here — that fills results[] and skips the
        # mandatory no-line build fallback at the end of run_ai_turn (leaving AIs with no corridor).
        _q_now = ops.get_build_queue() if hasattr(ops, 'get_build_queue') else []
        _has_line_job = any(
            b.get('player') == player and b.get('type') in ('line', 'line_extension') for b in (_q_now or [])
        )
        if (
            not ((first_calendar_year or ai_join_first_line_pending) and len(lines) == 0 and not _has_line_job)
            and spend > min_spendable_for_station
        ):
            rent_result = _try_rent_workers(ops, player, current_year, spend)
            if rent_result:
                return ('rent_workers', rent_result)
        if (
            has_lines and has_assets
            and (has_profitable_line or (has_line_ready_for_trainset and not (early_growth and years_from_start <= 12)))
            and net_income > 0
            and spend > min_marketplace
            and (not sustained_profit_maintenance or focus == 'marketplace')
            and not defer_lobby_marketplace
        ):
            buy_result = _try_buy_marketplace(ops, player, current_year, spend, focus, rng=rng)
            if buy_result:
                return ('buy', buy_result)
        if (
            lines_requiring_extension_for_station
            and route_extend_ok
            and spend > min_extend_spendable
        ):
            spend = _refresh_spendable()
            extend_result = _try_extend_line(
                ops, player, game_map, spend, current_year, points_with_pop,
                rng=rng, preset=preset, line_names_priority=lines_requiring_extension_for_station,
                require_profit_when_troubled=extension_profit_gate,
            )
            if extend_result:
                return ('extend_line', extend_result)
        if extend_ok and _can_discretionary_extend() and spend > min_extend_spendable:
            extend_result = _try_extend_line(
                ops,
                player,
                game_map,
                spend,
                current_year,
                points_with_pop,
                rng=rng,
                preset=preset,
                require_profit_when_troubled=extension_profit_gate,
            )
            if extend_result:
                return ('extend_line', extend_result)
        already_built = any(r[0] == 'create_line' for r in results)
        if wants_new_line and _new_line_ok() and not already_built and spend > min_spendable_for_station:
            spend = _refresh_spendable()
            max_cost = min(max_build_cost, spend)
            if max_cost > min_spendable_for_station:
                build_result = _try_build_line(ops, player, game_map, max_cost, current_year, points_with_pop, rng=rng, existing_routes=existing_routes, preset=preset)
                if _ai_line_create_result_ok(build_result):
                    return ('create_line', build_result)
        return None

    # Apply fare updates only when AI has lines; with no lines it should build instead.
    has_lines = len(player.get_line_names()) > 0
    fare_updates = _adjust_ai_fares(ops, player, current_year, game_map, rng) if has_lines else []
    schedule_survival_tight = (
        (osm_like_map and early_growth and not has_profitable_line)
        or (sustained_profit_phase and is_losing_money)
        or capital_preservation_vs_idle
        or (profit_stewardship and not is_wealthy_and_profitable)
    )

    def _tune_ai_line_economics_after_build(
        line_names: list = None,
        force_line_names: set = None,
    ):
        """Refresh fares and schedules when network composition changes mid-turn."""
        if not player.get_line_names():
            return
        schedule_updates = _adjust_ai_schedules(
            ops,
            player,
            game_map,
            has_profitable_line=has_profitable_line,
            is_losing_money=is_losing_money,
            is_wealthy_and_profitable=is_wealthy_and_profitable,
            early_growth=early_growth,
            schedule_survival_tight=schedule_survival_tight,
            line_names=line_names,
            force_line_names=force_line_names,
        )
        if schedule_updates:
            _do_action('set_schedule', {'lines': schedule_updates})
        fare_changes = _adjust_ai_fares(ops, player, current_year, game_map, rng, line_names=line_names)
        if fare_changes:
            _do_action('set_fares', {'lines': fare_changes})

    _has_network = bool(player.get_line_names()) or my_line_builds
    # Until a line is profitable, keep cash for workers and completion — marketplace buys here often caused early bankruptcy.
    can_attempt_focus = bool(
        _has_network
        and _refresh_spendable() > min(min_extend_spendable, _inf(600))
        and (
            focus in ('lobbying', 'marketplace', 'line_expansion', 'balanced')
            or has_profitable_line
            or route_extend_ok
            or (has_lines and years_from_start >= 2)
        )
    )
    # Action slot order: build/assign first; marketplace focus swaps action 2 and 3.
    all_slots = [_try_action1_build_extend_station, _try_action2_focus, _try_action3_situational]
    if focus == 'marketplace' and not (first_calendar_year or ai_join_first_line_pending or not _has_network):
        all_slots = [_try_action1_build_extend_station, _try_action3_situational, _try_action2_focus]

    if is_losing_money and not _turn_time_exceeded() and not _skip_first_turn_osm_discretionary:
        boot = _try_revenue_bootstrap()
        if boot:
            _do_action(boot[0], boot[1])

    # Attempt focus on most turns once the network exists.
    if can_attempt_focus and not _turn_time_exceeded() and not _skip_first_turn_osm_discretionary:
        focus_action = _try_action2_focus()
        if focus_action:
            _do_action(focus_action[0], focus_action[1])

    if (
        not _skip_first_turn_osm_discretionary
        and not _turn_time_exceeded()
        and (has_line_ready_for_trainset or any_line_needs_stations or my_line_builds)
    ):
        for _ in range(2):
            if _turn_time_exceeded():
                break
            boot = _try_revenue_bootstrap()
            if boot:
                _do_action(boot[0], boot[1])
            else:
                break

    # No completed lines: merge (if desperate) or build / buy line before any other action (incl. bankruptcy sells).
    no_line_names = len(player.get_line_names()) == 0
    if no_line_names and not ops.is_player_eliminated(player):
        if hasattr(ops, 'submit_move') and ops.is_player_desperate(player):
            mr = ops.submit_move(player, 'merge_into_another')
            if mr and mr.get('success'):
                _do_action('merge', mr)
                validate_ai_turn_results(ops, player, results)
                return results
        # First calendar year / join-year spawn: do not build here — the main slot loop runs action1 first.
        # Later-year no-line builds are handled by the main slot loop and the mandatory create_line tail below.
        if len(player.get_line_names()) == 0 and not _turn_time_exceeded():
            _qn = ops.get_build_queue() if hasattr(ops, 'get_build_queue') else []
            _myq = [b for b in _qn if b.get('player') == player and b.get('type') in ('line', 'line_extension')]
            if _myq and _refresh_spendable() > min_spendable_for_station:
                rr = _try_rent_workers(ops, player, current_year, _refresh_spendable())
                if rr:
                    _do_action('rent_workers', rr)
        # Do not marketplace-buy before the main slot loop on year 1 / join year: line_only buys can add a line without
        # create_line / queue entries and trip tests that require an explicit first-year build.
        if (
            len(player.get_line_names()) == 0
            and not _turn_time_exceeded()
            and not first_calendar_year
            and not ai_join_first_line_pending
        ):
            lb = _try_buy_marketplace(
                ops, player, current_year, _refresh_spendable(), focus, rng=rng, line_only=True,
            )
            if lb:
                _do_action('buy', lb)
        # Do not clear all_slots when no line is in *completed* names yet: a line may be queued and we still need
        # the main slot loop (e.g. rent_workers) and fallbacks. Clearing slots caused year-1830 idle turns when
        # stochastic OSM build failed once.

    # A desperate company (little money and no line that pays) asks another AI to take it over.
    if (player.get_line_names() and not _turn_time_exceeded() and hasattr(ops, 'is_player_desperate')
            and ops.is_player_desperate(player)):
        try:
            mr = ops.submit_move(player, 'merge_into_another')
        except Exception:
            mr = None
        if mr and mr.get('success'):
            _do_action('merge', mr)
            validate_ai_turn_results(ops, player, results)
            return results

    # Workers a war's draft took are hired back, as far as the money goes.
    if getattr(player, 'war_workers_to_rehire', None) and not _turn_time_exceeded():
        for entry in _ai_rehire_after_war(ops, player):
            _do_action('rent_workers', entry)

    # Losing lines are rescued (fare, timetable, spare vehicles) before anything is sold off
    # them, and sold only when that fails for years.
    if not _turn_time_exceeded() and game_map is not None:
        try:
            rescued = _ai_rescue_losing_lines(ops, player, game_map)
        except Exception:
            rescued = []
        for entry in rescued:
            _do_action('rescue_losing_line', entry)
        if rescued:
            money = ops.get_player_money(player)

    # Worn-out old trains (repairs, safety suits) are replaced while that still pays.
    if not _turn_time_exceeded() and game_map is not None:
        try:
            retired = _ai_retire_worn_out_trains(ops, player, game_map)
        except Exception:
            retired = []
        for entry in retired:
            _do_action('retire_old_train', entry)
        if retired:
            money = ops.get_player_money(player)

    # Low-cash guard: liquidate idle trainsets before bankruptcy threshold is hit.
    if money < _inf(5000) and not _turn_time_exceeded() and hasattr(ops, 'sell_trainset_for_half_price'):
        for ts in list(ops.get_unassigned_trainsets(player) or [])[:2]:
            try:
                r = ops.submit_move(player, 'sell_trainset', trainset=ts)
                if r.get('sale_price', 0):
                    _do_action('sell_trainset', r)
                    break
            except Exception:
                pass
    # Proactive austerity on OSM maps: only liquidate in-service stock when bankruptcy is near.
    if (
        not _turn_time_exceeded()
        and osm_like_map
        and years_from_start >= 8
        and net_income < 0
        and near_term_bankruptcy_risk
        and money < _inf(35000)
        and hasattr(ops, 'sell_trainset_for_half_price')
    ):
        # (never a line's last vehicle: every completed line keeps running; losing lines first)
        assigned_for_sale = _ai_in_service_sale_order(player, game_map)
        if assigned_for_sale:
            try:
                ts = assigned_for_sale[0]
                r = ops.submit_move(player, 'sell_trainset', trainset=ts)  # takes it off its line too
                if r.get('sale_price', 0):
                    _do_action('sell_trainset', r)
            except Exception:
                pass

    # Desperate: try survival actions first (sell assets, fire workers; merge proposals are handled at end-of-year UI)
    if about_to_go_bankrupt and not _turn_time_exceeded():
        # 0) If all easy cash is tied in assigned trainsets, unassign one and liquidate it.
        if hasattr(ops, 'sell_trainset_for_half_price'):
            # (never a line's last vehicle: every completed line keeps running; losing lines first)
            assigned_trainsets = _ai_in_service_sale_order(player, game_map)
            if assigned_trainsets:
                try:
                    ts = assigned_trainsets[0]
                    r = ops.submit_move(player, 'sell_trainset', trainset=ts)  # takes it off its line too
                    if r.get('sale_price', 0):
                        _do_action('sell_trainset', r)
                except Exception:
                    pass
        # 1) Sell unassigned trainsets first (fastest way to raise cash)
        if hasattr(ops, 'sell_trainset_for_half_price'):
            unassigned = list(ops.get_unassigned_trainsets(player) or [])
            for ts in unassigned[:3]:
                if _turn_time_exceeded():
                    break
                try:
                    r = ops.submit_move(player, 'sell_trainset', trainset=ts)
                    if r.get('sale_price', 0):
                        _do_action('sell_trainset', r)
                        if ops.get_player_money(player) > 0:
                            break
                except Exception:
                    pass
        # 2) Sell spare locomotives and railcars (rolling stock in inventory)
        if not _turn_time_exceeded():
            spare_locomotives = list(getattr(player, 'locomotives', []) or [])
            if spare_locomotives and hasattr(ops, 'sell_locomotive_for_half_price'):
                try:
                    loco = spare_locomotives[0]
                    r = ops.submit_move(player, 'sell_locomotive', locomotive=loco)
                    if r.get('sale_price', 0):
                        _do_action('sell_locomotive', r)
                except Exception:
                    pass
        if not _turn_time_exceeded():
            spare_railcars = list(getattr(player, 'railcars', []) or [])
            if spare_railcars and hasattr(ops, 'sell_railcar_for_half_price'):
                try:
                    rc = spare_railcars[0]
                    r = ops.submit_move(player, 'sell_railcar', railcar=rc)
                    if r.get('sale_price', 0):
                        _do_action('sell_railcar', r)
                except Exception:
                    pass
        # 3) As last resort, fire workers to cut future costs (lawyers first, then construction, then
        # engineers driving no train; maintenance workers draw no yearly pay)
        if not _turn_time_exceeded() and hasattr(ops, 'fire_workers') and hasattr(ops, 'get_max_fireable_workers'):
            from worker import CONSTRUCTION_WORKER, ENGINEER, LAWYER
            for wname in (LAWYER.name, CONSTRUCTION_WORKER.name, ENGINEER.name):
                max_fire = ops.get_max_fireable_workers(player, wname)
                if wname == ENGINEER.name:
                    max_fire = min(max_fire, int(player.get_engineer_count() or 0)
                                   - int(ops.get_player_assigned_trainsets_count(player) or 0))
                if max_fire >= 1:
                    try:
                        r = ops.submit_move(player, 'fire_workers', worker_type_name=wname, quantity=max_fire)
                        if r.get('success'):
                            _do_action('fire_workers', r)
                            break
                    except Exception:
                        pass

    _ai_keep_worker_salaries_safe()

    # Lines with two open stations run from the start of the turn (backstop for the
    # build-completion hook in Operations.process_build_queue).
    enacted = ai_enact_schedules_on_ready_lines(ops, player)
    if enacted:
        _do_action('set_schedule', {'lines': enacted})
    # Retroactive stops on built lines (transfers, other lines nearby, population centres).
    if not _turn_time_exceeded():
        for infill in ai_add_infill_stations(ops, player):
            _do_action('add_station', infill)

    schedule_kwargs = {
        'has_profitable_line': has_profitable_line,
        'is_losing_money': is_losing_money,
        'is_wealthy_and_profitable': is_wealthy_and_profitable,
        'early_growth': early_growth,
        'schedule_survival_tight': schedule_survival_tight or near_term_bankruptcy_risk,
    }
    if has_lines and not _turn_time_exceeded() and not _skip_first_turn_osm_discretionary:
        for _ in range(16):
            if _turn_time_exceeded():
                break
            mandatory = _try_mandatory_network_growth_action(
                ops, player, game_map, current_year,
                spendable=_refresh_spendable(),
                min_spendable_for_station=min_spendable_for_station,
                min_extend_spendable=min_extend_spendable,
                route_extend_ok=route_extend_ok,
                extension_profit_gate=extension_profit_gate,
                points_with_pop=points_with_pop,
                rng=rng,
                preset=preset,
                focus=focus,
                any_line_needs_stations=any_line_needs_stations,
                lines_requiring_extension_for_station=lines_requiring_extension_for_station,
                schedule_kwargs=schedule_kwargs,
                line_build_complete=line_build_complete,
            )
            if not mandatory:
                break
            _do_action(mandatory[0], mandatory[1])

    if line_build_complete and route_extend_ok and has_lines and not _turn_time_exceeded():
        for _ in range(8):
            if _turn_time_exceeded():
                break
            extend_action = _try_mandatory_extend_completed_lines(
                ops, player, game_map, current_year, _refresh_spendable(),
                min_extend_spendable, route_extend_ok, extension_profit_gate,
                points_with_pop, rng, preset, lines_requiring_extension_for_station,
                line_build_complete=True,
            )
            if not extend_action:
                break
            _do_action(extend_action[0], extend_action[1])

    for slot in all_slots:
        if _turn_time_exceeded():
            break
        if _skip_first_turn_osm_discretionary and slot is not _try_action1_build_extend_station:
            continue
        _turn_ctx['points_with_pop'] = points_with_pop
        action = slot()
        if action:
            _do_action(action[0], action[1])

    if surplus_cash_expand and not _turn_time_exceeded() and not _skip_first_turn_osm_discretionary:
        for _ in range(3):
            if _turn_time_exceeded() or _took_core_network_action():
                break
            extra = _try_action1_build_extend_station()
            if extra:
                _do_action(extra[0], extra[1])
            else:
                break

    _ai_keep_worker_salaries_safe()
    # Lawyers with nothing to do draft a permanent tax cut; ready drafts go to the committee.
    if not _turn_time_exceeded():
        try:
            for _wire in _ai_wire_light_rail(ops, player) + _ai_build_busway(ops, player):
                _do_action(_wire[0], _wire[1])
            for _law_action in _ai_wage_lawfare(ops, player, rng, focus):
                _do_action(_law_action[0], _law_action[1])
            for _law_action in _ai_draft_and_submit_tax_laws(ops, player):
                _do_action(_law_action[0], _law_action[1])
        except Exception:
            pass

    if has_lines:
        force_schedule_lines = set(_lines_needing_schedule_timetable(map_lines, player, ops))
        for _ in range(8):
            if _turn_time_exceeded():
                break
            schedule_updates = _adjust_ai_schedules(
                ops,
                player,
                game_map,
                has_profitable_line=has_profitable_line,
                is_losing_money=is_losing_money,
                is_wealthy_and_profitable=is_wealthy_and_profitable,
                early_growth=early_growth,
                schedule_survival_tight=schedule_survival_tight or near_term_bankruptcy_risk,
                force_line_names=force_schedule_lines,
            )
            if not schedule_updates:
                break
            _do_action('set_schedule', {'lines': schedule_updates})

    if has_lines and not _turn_time_exceeded():
        fare_changes = _adjust_ai_fares(ops, player, current_year, game_map, rng)
        if fare_changes:
            _do_action('set_fares', {'lines': fare_changes})

    if public_ta_active and not _turn_time_exceeded() and not _skip_first_turn_osm_discretionary:
        while not _turn_time_exceeded():
            lb = _try_buy_marketplace(
                ops, player, current_year, _refresh_spendable(), focus,
                rng=rng, line_only=True, prefer_player_sold_lines=True,
            )
            if not lb:
                break
            _do_action('buy', lb)

    _q_tail = ops.get_build_queue() if hasattr(ops, 'get_build_queue') else []
    _my_line_q_tail = [
        b for b in (_q_tail or [])
        if b.get('player') == player and b.get('type') in ('line', 'line_extension')
    ]
    _need_forced_line = (
        getattr(player, 'is_ai', False)
        and not ops.is_player_eliminated(player)
        and len(player.get_line_names()) == 0
        and not _my_line_q_tail
        and not any(a == 'create_line' for a, _ in results)
    )
    if (len(results) == 0 or _need_forced_line) and not _skip_first_turn_osm_discretionary:
        # Strong no-line fallback: prefer creating or buying a line over "minimum turn" bookkeeping.
        # Runs before empty-slot rent recovery so we never fill results[] with rent_workers and skip this block.
        if getattr(player, 'is_ai', False) and not ops.is_player_eliminated(player) and len(player.get_line_names()) == 0:
            q = ops.get_build_queue() if hasattr(ops, 'get_build_queue') else []
            my_line_q = [b for b in q if b.get('player') == player and b.get('type') in ('line', 'line_extension')]
            if not my_line_q:
                forced = None
                if first_calendar_year or ai_join_first_line_pending:
                    forced = _try_force_first_turn_line_build(
                        ops, player, game_map, current_year, rng, preset,
                        existing_routes=opener_overlap_routes, points_with_pop=points_with_pop,
                    )
                else:
                    spend = max(0, _refresh_spendable())
                    money_now = max(0, int(ops.get_player_money(player)))
                    _uses_osm_roads = _ai_map_uses_street_build(game_map, preset)
                    force_cap = _ai_budget_bounds(
                        ops, current_year, max(spend, money_now),
                        ceiling=(120000 if _uses_osm_roads else 20000),
                    )
                    forced = _try_build_line(
                        ops, player, game_map, force_cap, current_year, points_with_pop,
                        rng=rng, existing_routes=opener_overlap_routes, preset=preset,
                    )
                if _ai_line_create_result_ok(forced):
                    if first_calendar_year or ai_join_first_line_pending:
                        _ai_mark_first_year_opener_attempted(ops)
                    _do_action('create_line', forced)
                elif not (first_calendar_year or ai_join_first_line_pending):
                    spend = max(0, _refresh_spendable())
                    money_now = max(0, int(ops.get_player_money(player)))
                    lb = _try_buy_marketplace(
                        ops, player, current_year, max(spend, money_now), focus, rng=rng, line_only=True,
                    )
                    if lb:
                        _do_action('buy', lb)
        # No synthetic bookkeeping actions — empty results are shown as "No actions" in AI Watch.
    # If the slot loop produced nothing, try cheap recovery (rent/extend); line creation is handled again below for no-line AIs.
    if len(results) == 0:
        spend = _refresh_spendable()
        if spend >= 800:
            # If we still have no line on year 1 / join-year, do NOT rent workers as a substitute for a build opener.
            # The Living-AI no-line block below must get the chance to create/queue a line.
            _q_now = ops.get_build_queue() if hasattr(ops, "get_build_queue") else []
            _has_line_job = any(
                b.get("player") == player and b.get("type") in ("line", "line_extension") for b in (_q_now or [])
            )
            _no_line_opener_due = (first_calendar_year or ai_join_first_line_pending) and len(player.get_line_names()) == 0 and not _has_line_job
            if not _no_line_opener_due:
                rent_result = _try_rent_workers(ops, player, current_year, spend)
                if rent_result:
                    _do_action('rent_workers', rent_result)
                elif route_extend_ok and spend > min_extend_spendable:
                    extend_result = _try_extend_line(ops, player, game_map, spend, current_year, points_with_pop, rng=rng, preset=preset)
                    if extend_result:
                        _do_action('extend_line', extend_result)
    # Every alive AI must take at least one non-pass action per turn: try fare/schedule, then add_station, assign, buy, lobby
    if len(results) == 0 and has_lines:
        if fare_updates:
            _do_action('set_fares', {'lines': fare_updates})
        else:
            fallback_schedule = _adjust_ai_schedules(
                ops,
                player,
                game_map,
                has_profitable_line=has_profitable_line,
                is_losing_money=is_losing_money,
                is_wealthy_and_profitable=is_wealthy_and_profitable,
                early_growth=early_growth,
                schedule_survival_tight=schedule_survival_tight or near_term_bankruptcy_risk,
            )
            if fallback_schedule:
                _do_action('set_schedule', {'lines': fallback_schedule})
    # If still no action, try add_station / assign_trainset / buy / lobby so we get a non-pass action when possible
    if len(results) == 0:
        spend = _refresh_spendable()
        lines = player.get_line_names()
        map_lines = game_map.get_lines_by_name() or {}
        if lines and spend >= _inf(500):
            for ln in lines:
                line = map_lines.get(ln)
                if not line or not hasattr(line, 'get_stations'):
                    continue
                if len(line.get_stations()) >= 2:
                    continue
                min_spacing = _get_ai_station_spacing(line_name=ln, line=line)
                pt = _pick_station_point(ops, game_map, ln, line, points_with_pop, set(), min_spacing=min_spacing, player=player)
                if pt:
                    name = _generate_ai_station_name(ops, game_map, pt[0], pt[1], current_year, line_name=ln)
                    r = _try_ai_add_station(ops, player, ln, name, pt[0], pt[1])
                    if r:
                        _do_action('add_station', {**r, 'line_name': ln, 'station_name': name, 'point': (pt[0], pt[1])})
                        break
        if len(results) == 0:
            unassigned = ops.get_unassigned_trainsets(player)
            # (Rail lines only: with none, there is nowhere to put a trainset.)
            rail_lines = [ln for ln in (lines or []) if map_lines.get(ln) and not _line_is_bus(map_lines.get(ln))
                          and not _line_is_ferry(map_lines.get(ln))]
            lines_with_stations = [ln for ln in rail_lines if map_lines.get(ln) and len((map_lines.get(ln).get_stations() if hasattr(map_lines.get(ln), 'get_stations') else [])) >= 2]
            if unassigned and lines_with_stations:
                asg = int(ops.get_player_assigned_trainsets_count(player) if hasattr(ops, 'get_player_assigned_trainsets_count') else 0)
                if early_growth and net_income < 0 and asg >= 1 and not lines_missing_trainsets:
                    lines_with_stations = []
            if unassigned and lines_with_stations:
                eng_rent = _try_rent_engineer_for_assignment(
                    ops, player, current_year, _refresh_spendable(), game_map,
                )
                if eng_rent:
                    _do_action('rent_workers', eng_rent)
                ts = unassigned[0]
                best_line = _pick_best_line_for_trainset(ops, player, ts, lines_with_stations)
                if best_line:
                    try:
                        _ai_assign_move(ops, player, 'trainset', trainset=ts, line_name=best_line)
                        _do_action('assign_trainset', {'line': best_line})
                    except Exception:
                        pass
        if len(results) == 0 and has_assets and spend > 2000:
            _fallback_buy_ok = net_income > 0 or (
                focus == 'marketplace' and years_from_start >= 4 and net_income > -_inf(3500)
            )
            if _fallback_buy_ok:
                if not has_lines:
                    # If the AI reaches a "buy" consideration without any lines, it must build instead.
                    build_cap = min(spend, 8000 if current_year <= 1840 else 12000)
                    build_result = _try_build_line_stochastic(
                        ops, player, game_map, build_cap, current_year, points_with_pop,
                        existing_routes, preset,
                    )
                    if _ai_line_create_result_ok(build_result):
                        _do_action('create_line', build_result)
                else:
                    _skip_market_early = (
                        near_term_bankruptcy_risk
                        and early_growth
                        and years_from_start <= 12
                        and not has_profitable_line
                        and focus != 'marketplace'
                    )
                    if not _skip_market_early:
                        buy_result = _try_buy_marketplace(ops, player, current_year, spend, focus, rng=rng)
                        if buy_result:
                            _do_action('buy', buy_result)
        _lobby_floor = _inf(2200) if focus == 'lobbying' else _inf(4000)
        _lobby_when_early_loss = (
            focus == 'lobbying' and years_from_start >= 4 and net_income > -2500
        )
        if (
            len(results) == 0 and spend > _lobby_floor and len(player.get_line_names()) > 0
            and (
                not (early_growth and years_from_start <= 12 and not has_profitable_line and near_term_bankruptcy_risk)
                or _lobby_when_early_loss
            )
        ):
            lobby_result = _try_lobby(ops, player, spend, focus=focus, rng=rng)
            if lobby_result:
                _do_action('lobby', lobby_result)

    # Living AI with no lines and no line in the build queue must create a line (every turn).
    if (
        getattr(player, 'is_ai', False)
        and ops
        and hasattr(ops, 'is_player_eliminated')
        and not ops.is_player_eliminated(player)
        and not _skip_first_turn_osm_discretionary
    ):
        if len(player.get_line_names()) == 0:
            q = ops.get_build_queue() if hasattr(ops, 'get_build_queue') else []
            my_line_q = [b for b in q if b.get('player') == player and b.get('type') in ('line', 'line_extension')]
            if not my_line_q and not any(a == 'create_line' for a, _ in results):
                if first_calendar_year or ai_join_first_line_pending:
                    forced = _try_force_first_turn_line_build(
                        ops, player, game_map, current_year, rng, preset,
                        existing_routes=opener_overlap_routes, points_with_pop=points_with_pop,
                    )
                else:
                    _uses_osm_roads = _ai_map_uses_street_build(game_map, preset)
                    force_cap = _ai_budget_bounds(
                        ops, current_year, ops.get_player_money(player),
                        ceiling=(120000 if _uses_osm_roads else 15000),
                    )
                    forced = _try_build_line(
                        ops, player, game_map, force_cap, current_year, points_with_pop,
                        rng=rng, existing_routes=opener_overlap_routes, preset=preset,
                    )
                if _ai_line_create_result_ok(forced):
                    if first_calendar_year or ai_join_first_line_pending:
                        _ai_mark_first_year_opener_attempted(ops)
                    _do_action('create_line', forced)

    # Encourage visible expansion through mid-game when affordable.
    if (
        getattr(player, "is_ai", False)
        and not ops.is_player_eliminated(player)
        and int(current_year) <= 1841
        and build_expand_count < 4
        and not (first_calendar_year or ai_join_first_line_pending)
        and (profitable_operation or not (near_term_bankruptcy_risk or about_to_go_bankrupt))
        and not _turn_time_exceeded()
    ):
        try:
            spend_now = _refresh_spendable()
            if len(player.get_line_names()) > 0 and route_extend_ok and spend_now > min_extend_spendable:
                ext = _try_extend_line(
                    ops,
                    player,
                    game_map,
                    spend_now,
                    current_year,
                    points_with_pop,
                    rng=rng,
                    preset=preset,
                    require_profit_when_troubled=extension_profit_gate,
                )
                if ext:
                    _do_action("extend_line", ext)
            elif wants_new_line and _new_line_ok() and spend_now > min_spendable_for_station:
                max_cost = min(max_build_cost, spend_now)
                br = _try_build_line(
                    ops,
                    player,
                    game_map,
                    max_cost,
                    current_year,
                    points_with_pop,
                    rng=rng,
                    existing_routes=existing_routes,
                    preset=preset,
                )
                if _ai_line_create_result_ok(br):
                    _do_action("create_line", br)
        except Exception:
            pass

    # Prefer network growth over passive bookkeeping whenever expansion is affordable.
    if (
        getattr(player, "is_ai", False)
        and not ops.is_player_eliminated(player)
        and len(player.get_line_names()) > 0
        and not _turn_time_exceeded()
        and not any(a in ("create_line", "extend_line") for a, _ in results)
    ):
        try:
            spend_now = _refresh_spendable()
            if route_extend_ok and spend_now > min_extend_spendable:
                for _ in range(2):
                    spend_now = _refresh_spendable()
                    ext = _try_extend_line(
                        ops,
                        player,
                        game_map,
                        spend_now,
                        current_year,
                        points_with_pop,
                        rng=rng,
                        preset=preset,
                        require_profit_when_troubled=extension_profit_gate,
                    )
                    if ext:
                        _do_action("extend_line", ext)
                    else:
                        break
            elif wants_new_line and _new_line_ok() and spend_now > min_spendable_for_station:
                max_cost = min(max_build_cost, spend_now)
                br = _try_build_line(
                    ops,
                    player,
                    game_map,
                    max_cost,
                    current_year,
                    points_with_pop,
                    rng=rng,
                    existing_routes=existing_routes,
                    preset=preset,
                )
                if _ai_line_create_result_ok(br):
                    _do_action("create_line", br)
        except Exception:
            pass

    # Final flake guard: multi-AI year-1 / join-year can rarely exhaust stochastic paths; one last preset pull before validate.
    if (
        (first_calendar_year or ai_join_first_line_pending)
        and getattr(player, 'is_ai', False)
        and not ops.is_player_eliminated(player)
        and len(player.get_line_names()) == 0
        and not any(a == 'create_line' for a, _ in results)
    ):
        q = ops.get_build_queue() if hasattr(ops, 'get_build_queue') else []
        if not any(b.get('player') == player and b.get('type') in ('line', 'line_extension') for b in (q or [])):
            _osm_lr = _ai_map_uses_street_build(game_map, preset)
            if _osm_lr:
                cap = _ai_budget_bounds(ops, current_year, ops.get_player_money(player))
                lr = _try_ai_two_point_line_build(
                    ops, player, game_map, cap, current_year, rng, preset,
                    existing_routes=opener_overlap_routes, relaxed=True,
                )
                if _ai_line_create_result_ok(lr):
                    _do_action('create_line', lr)

    if (
        (first_calendar_year or ai_join_first_line_pending)
        and len(player.get_line_names()) == 0
    ):
        q = ops.get_build_queue() if hasattr(ops, 'get_build_queue') else []
        if not any(
            b.get('player') == player and b.get('type') in ('line', 'line_extension')
            for b in (q or [])
        ):
            has_create_line = any(a == 'create_line' for a, _ in results)
            if not has_create_line and _preset_requires_street_polylines(game_map, preset):
                cap = _ai_budget_bounds(ops, current_year, ops.get_player_money(player))
                direct = _try_ai_two_point_line_build(
                    ops, player, game_map, cap, current_year, rng, preset,
                    existing_routes=opener_overlap_routes, relaxed=True,
                )
                if _ai_line_create_result_ok(direct):
                    _do_action('create_line', direct)

    _NETWORK_GROWTH_ACTIONS = frozenset({
        'create_line', 'extend_line', 'add_station', 'assign_trainset',
        'lobby', 'buy', 'rent_workers',
    })
    _PASSIVE_ONLY_ACTIONS = frozenset({
        'set_fares', 'set_schedule', 'fire_workers', 'sell_trainset', 'sell_locomotive',
        'sell_railcar', 'adjust_worker_salary', 'file_lawsuit', 'rescue_losing_line', 'retire_old_train',
    })

    def _try_force_core_network_expansion() -> bool:
        """Spend surplus cash on stations, extensions, or new lines before passive bookkeeping."""
        if _turn_time_exceeded() or not player.get_line_names():
            return False
        spend = _refresh_spendable()
        if spend <= min(min_extend_spendable, _inf(500)):
            return False
        lines = player.get_line_names()
        if spend >= _inf(500):
            for ln in lines:
                line = (game_map.get_lines_by_name() or {}).get(ln)
                if not line:
                    continue
                stations = line.get_stations() if hasattr(line, 'get_stations') else []
                if len(stations) >= 2:
                    continue
                min_spacing = _get_ai_station_spacing(line_name=ln, line=line)
                pt = _pick_station_point(
                    ops, game_map, ln, line, points_with_pop, set(),
                    min_spacing=min_spacing, player=player,
                )
                if pt:
                    name = _generate_ai_station_name(
                        ops, game_map, pt[0], pt[1], current_year, line_name=ln,
                    )
                    r = _try_ai_add_station(ops, player, ln, name, pt[0], pt[1])
                    if r:
                        _do_action('add_station', {**r, 'line_name': ln, 'station_name': name, 'point': (pt[0], pt[1])})
                        return True
        if route_extend_ok and _can_discretionary_extend() and spend > min_extend_spendable:
            extends_done = 0
            for _ in range(5):
                spend = _refresh_spendable()
                ext = _try_extend_line(
                    ops, player, game_map, spend, current_year, points_with_pop,
                    rng=rng, preset=preset,
                    line_names_priority=lines_requiring_extension_for_station or None,
                    require_profit_when_troubled=False,
                )
                if ext:
                    _do_action('extend_line', ext)
                    extends_done += 1
                    if extends_done >= 2:
                        return True
                else:
                    break
            if extends_done:
                return True
        spend = _refresh_spendable()
        if spend > min_spendable_for_station:
            cap = min(max_build_cost, spend)
            br = _try_build_line(
                ops, player, game_map, cap, current_year, points_with_pop,
                rng=rng, existing_routes=existing_routes, preset=preset,
            )
            if _ai_line_create_result_ok(br):
                _do_action('create_line', br)
                return True
        return False

    def _try_mandatory_network_or_focus_action():
        """Last resort: AIs with lines must not finish on passive bookkeeping only."""
        if (
            not getattr(player, 'is_ai', False)
            or ops.is_player_eliminated(player)
            or not player.get_line_names()
            or _turn_time_exceeded()
        ):
            return
        if _took_core_network_action():
            return
        action_names = [a for a, _ in results]
        if action_names and not all(a in _PASSIVE_ONLY_ACTIONS for a in action_names):
            if surplus_cash_expand:
                if _try_force_core_network_expansion():
                    return
            return
        spend = _refresh_spendable()
        if route_extend_ok and _can_discretionary_extend() and spend > min_extend_spendable:
            ext = _try_extend_line(
                ops, player, game_map, spend, current_year, points_with_pop,
                rng=rng, preset=preset,
                line_names_priority=lines_requiring_extension_for_station or None,
                require_profit_when_troubled=extension_profit_gate,
            )
            if ext:
                _do_action('extend_line', ext)
                return
        if spend >= _inf(500):
            for ln in player.get_line_names():
                line = (game_map.get_lines_by_name() or {}).get(ln)
                if not line or len(line.get_stations() if hasattr(line, 'get_stations') else []) >= 2:
                    continue
                min_spacing = _get_ai_station_spacing(line_name=ln, line=line)
                pt = _pick_station_point(
                    ops, game_map, ln, line, points_with_pop, set(),
                    min_spacing=min_spacing, player=player,
                )
                if pt:
                    name = _generate_ai_station_name(
                        ops, game_map, pt[0], pt[1], current_year, line_name=ln,
                    )
                    r = _try_ai_add_station(ops, player, ln, name, pt[0], pt[1])
                    if r:
                        _do_action('add_station', {**r, 'line_name': ln, 'station_name': name, 'point': (pt[0], pt[1])})
                        return
        unassigned = list(ops.get_unassigned_trainsets(player) or [])
        lines_with_stations = [
            ln for ln in player.get_line_names()
            if map_lines.get(ln)
            and len((map_lines.get(ln).get_stations() if hasattr(map_lines.get(ln), 'get_stations') else [])) >= 2
        ]
        if unassigned and lines_with_stations:
            eng_rent = _try_rent_engineer_for_assignment(
                ops, player, current_year, _refresh_spendable(), game_map,
            )
            if eng_rent:
                _do_action('rent_workers', eng_rent)
            ts = unassigned[0]
            best_line = _pick_best_line_for_trainset(ops, player, ts, lines_with_stations)
            if best_line:
                try:
                    _ai_assign_move(ops, player, 'trainset', trainset=ts, line_name=best_line)
                    _do_action('assign_trainset', {'line': best_line})
                    return
                except Exception:
                    pass
        spend = _refresh_spendable()
        if focus == 'lobbying' and spend > _inf(1200) and net_income > -_inf(3500):
            lawsuit_result = _try_file_lawsuit(ops, player, rng, focus='lobbying')
            if lawsuit_result:
                _do_action('file_lawsuit', lawsuit_result)
                return
            lobby_result = _try_lobby(ops, player, spend, focus='lobbying', rng=rng)
            if lobby_result:
                _do_action('lobby', lobby_result)
                return
        if focus in ('marketplace', 'balanced') and spend > max(_inf(1200), min_marketplace // 2):
            buy_result = _try_buy_marketplace(ops, player, current_year, spend, focus, rng=rng)
            if buy_result:
                _do_action('buy', buy_result)
                return
        if focus == 'line_expansion' and wants_new_line and _new_line_ok() and spend > min_spendable_for_station:
            max_cost = min(max_build_cost, spend)
            if max_cost > min_spendable_for_station:
                build_result = _try_build_line(
                    ops, player, game_map, max_cost, current_year, points_with_pop,
                    rng=rng, existing_routes=existing_routes, preset=preset,
                )
                if _ai_line_create_result_ok(build_result):
                    _do_action('create_line', build_result)
                    return
        if spend > min_spendable_for_station:
            rent_result = _try_rent_workers(ops, player, current_year, spend)
            if rent_result:
                _do_action('rent_workers', rent_result)

    if not _skip_first_turn_osm_discretionary:
        _try_mandatory_network_or_focus_action()

    if surplus_cash_expand and not _took_core_network_action() and not _turn_time_exceeded() and not _skip_first_turn_osm_discretionary:
        _try_force_core_network_expansion()

    # Year-1 opener: never finish with zero actions when no line is queued.
    if _ai_needs_first_turn_line(
        ops, player,
        first_calendar_year=first_calendar_year,
        ai_join_first_line_pending=ai_join_first_line_pending,
    ) and not results and not _turn_time_exceeded():
        ops._ai_turn_deadline_mono = ai_clock.now() + 12.0 * AI_CLOCK_REAL_SECONDS
        forced = _try_force_first_turn_line_build(
            ops, player, game_map, current_year, rng, preset,
            existing_routes=opener_overlap_routes, points_with_pop=points_with_pop,
        )
        if _ai_line_create_result_ok(forced):
            _ai_mark_first_year_opener_attempted(ops)
            _do_action('create_line', forced)

    if surplus_cash_expand and _ai_debug_notifications_enabled(ops):
        spend_end = _refresh_spendable()
        if (
            not _took_core_network_action()
            and not my_line_builds
            and spend_end > min_extend_spendable
            and not _turn_time_exceeded()
            and not profitable_operation
            and not has_profitable_line
            and player_profit <= 0
        ):
            ref = _ai_starting_money_reference(ops)
            _record_ai_debug_issue(
                ops,
                player,
                (
                    f"Year {current_year}: cash ${money:,} exceeds starting ${ref:,} with a small network "
                    f"and inconsistent profitability, but no build/extend/station action was taken "
                    f"(spendable ${spend_end:,})."
                ),
            )

    # The full-line help and the cash expansion below get their own time on top of the turn
    # clock: on a big street map one line search can use up the whole normal turn.
    expansion = _ai_cash_expansion_lines(ops, player)
    if ops is not None:
        from game_presets import AI_CASH_EXPANSION_MAX_EXTRA_SECONDS, AI_CASH_EXPANSION_SECONDS_PER_LINE
        extra = 15.0 + min(AI_CASH_EXPANSION_MAX_EXTRA_SECONDS, AI_CASH_EXPANSION_SECONDS_PER_LINE * expansion)
        if expansion and (ai_plays_to_win(player) or _ai_years_without_new_line(ops, player) >= AI_LONG_SEARCH_AFTER_YEARS):
            extra *= 2   # (more searches: see the expansion below)
        ops._ai_turn_deadline_mono = max(float(getattr(ops, '_ai_turn_deadline_mono', 0) or 0),
                                         ai_clock.now() + extra * AI_CLOCK_REAL_SECONDS)

    # Lines that turned riders away last year come first: railcars, more vehicles and the most
    # trains/hour at the peak, as far as the money goes.
    if True:
        try:
            relieved = _ai_relieve_full_lines(ops, player, game_map)
        except Exception:
            relieved = []
        for entry in relieved:
            _do_action('relieve_full_line', entry)
        # Lines that pay well but run as often as their vehicles allow get more vehicles.
        try:
            grown = _ai_grow_paying_lines(ops, player, game_map)
        except Exception:
            grown = []
        for entry in grown:
            _do_action('grow_paying_line', entry)
        # An express version of a busy line, on the same track, where it should pay.
        try:
            express = _ai_try_express_line(ops, player, game_map)
        except Exception:
            express = None
        if express:
            _do_action('duplicate_line', express)

    # A company sitting on far more cash than it needs expands quickly: more new lines this turn
    # (extensions where it may not open more lines), never leaving the money idle.
    if expansion and not _turn_time_exceeded():
        ops._ai_osm_build_cap_bonus = expansion + int(getattr(ops, '_ai_osm_full_build_calls', 0) or 0)
        try:
            # Searches are random: a failed one is retried; two failures in a row end the expansion.
            failures = opened = 0
            # Companies playing to win (see ai_plays_to_win) keep trying after more misses.
            max_failures = 4 if ai_plays_to_win(player) else 3
            tried = {   # (kinds of line that found no place this turn)
                k for k, y in (getattr(player, '_ai_kind_failed_years', None) or {}).items() if y == int(current_year)}
            if not _ai_pick_open_kind(ops, player, tried):
                from ai_specialties import branch_out
                if not _took_core_network_action() and branch_out(ops, player):
                    _ai_pick_open_kind(ops, player, tried)
            tally = _ai_turn_search(ops)
            for _ in range(expansion + max_failures):
                if _ai_turn_time_low(ops, 5.0) or failures >= max_failures or opened >= expansion:
                    break
                if tally is not None:
                    tally['failed_lines'] = 0   # (each kind of line gets its own tries)
                spend_now = max(_refresh_spendable(), _ai_rescue_money(ops, player))
                built = None
                if not _ai_specialty_line_limit_reached(ops, player):
                    # (each kind of line still to try gets its share of the time left)
                    from ai_specialties import specialties_of
                    others = [k for k in specialties_of(player) if k not in tried and k != _AI_TURN_SPECIALTY]
                    if _ai_cannot_wait(ops, player):   # (time enough for each kind it will really search)
                        fresh = sum(1 for k in others if not _ai_kind_failed_lately(player, k, current_year))
                        others = max(fresh, min(len(others), AI_KINDS_SEARCHED_A_TURN - 1 - len(tried)))
                    else:
                        others = len(others)
                    turn_ends, now = ops._ai_turn_deadline_mono, ai_clock.now()
                    ops._ai_turn_deadline_mono = now + (turn_ends - now) / (1 + min(2, others))
                    try:
                        built = _try_build_line(
                            ops, player, game_map, spend_now, current_year, points_with_pop=points_with_pop,
                            rng=rng, existing_routes=_get_existing_line_routes_for_overlap(ops, game_map),
                            preset=preset,
                        )
                    finally:
                        ops._ai_turn_deadline_mono = turn_ends
                if _ai_line_create_result_ok(built):
                    _do_action('create_line', built)
                    failures = 0
                    opened += 1
                    continue
                extended = _try_extend_line(
                    ops, player, game_map, spend_now, current_year, points_with_pop, rng=rng, preset=preset,
                )
                if extended:
                    _do_action('extend_line', extended)
                    failures = 0
                    opened += 1
                    continue
                failures += 1
                # The company's other kinds of line come next, then one it takes up now.
                tried.add(_AI_TURN_SPECIALTY)
                if not _ai_pick_open_kind(ops, player, tried):
                    from ai_specialties import branch_out
                    if opened or _took_core_network_action() or not branch_out(ops, player) \
                            or not _ai_pick_open_kind(ops, player, tried):
                        break
        finally:
            ops._ai_osm_build_cap_bonus = 0

    # Never leave a living AI with zero actions when schedule/fare/rent adjustments are still available.
    if (
        not results
        and getattr(player, 'is_ai', False)
        and ops
        and not ops.is_player_eliminated(player)
        and not _turn_time_exceeded()
    ):
        if player.get_line_names():
            schedule_updates = _adjust_ai_schedules(
                ops,
                player,
                game_map,
                has_profitable_line=has_profitable_line,
                is_losing_money=is_losing_money,
                is_wealthy_and_profitable=is_wealthy_and_profitable,
                early_growth=early_growth,
                schedule_survival_tight=schedule_survival_tight or near_term_bankruptcy_risk,
            )
            if schedule_updates:
                _do_action('set_schedule', {'lines': schedule_updates})
        if not results and player.get_line_names():
            fare_changes = _adjust_ai_fares(ops, player, current_year, game_map, rng)
            if fare_changes:
                _do_action('set_fares', {'lines': fare_changes})
        if not results:
            spend_fb = max(_refresh_spendable(), min(_inf(3000), int(ops.get_player_money(player) * 0.15)))
            if spend_fb >= _inf(300):
                rent_result = _try_rent_workers(ops, player, current_year, spend_fb)
                if rent_result:
                    _do_action('rent_workers', rent_result)
        if not results:
            for slot_fn in (_try_action2_focus, _try_action3_situational):
                if _turn_time_exceeded():
                    break
                extra = slot_fn()
                if extra:
                    _do_action(extra[0], extra[1])
                    break
        if not results:
            _try_mandatory_network_or_focus_action()
        if not results and player.get_line_names():
            # Last resort: record a schedule pass so the year is not idle when all discretionary checks noop.
            _do_action('set_schedule', {'lines': [player.get_line_names()[0]]})

    return _ai_handle_street_compliance_at_turn_end(
        ops, player, game_map, current_year, preset, results,
        first_calendar_year=first_calendar_year,
        ai_join_first_line_pending=ai_join_first_line_pending,
        progress_callback=progress_callback,
        deadline_sec=deadline_sec,
        street_index_retry=_street_index_retry,
    )


# Used by :func:`_best_osm_turn1_pair_from_top_population` (must exist before that helper).
MIN_LINE_LENGTH_GRID = 0.55


def _ai_round_grid_point(p) -> tuple[float, float]:
    """Grid coordinates for AI builds are rounded to thousandths (~1 m).

    Hundredths (~11 m) would push street-following vertices off their polylines by more
    than the 10 m connector allowance.
    """
    if isinstance(p, (list, tuple)) and len(p) >= 2:
        return (round(float(p[0]), 3), round(float(p[1]), 3))
    return (round(float(getattr(p, 'x', 0)), 3), round(float(getattr(p, 'y', 0)), 3))


def _ai_round_route_points(points: list) -> list:
    out = []
    for p in (points or []):
        rp = _ai_round_grid_point(p)
        if out and rp == out[-1]:
            continue
        out.append(rp)
    return out


def _ai_route_street_detour_ratio(points: list) -> float:
    pts = _ai_round_route_points(points)
    if len(pts) < 2:
        return 0.0
    start, end = pts[0], pts[-1]
    direct = math.hypot(end[0] - start[0], end[1] - start[1])
    if direct <= 1e-9:
        return 0.0
    total = sum(
        math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
        for i in range(len(pts) - 1)
    )
    return total / direct


def _ai_route_is_axis_aligned_grid_shortcut(points: list) -> bool:
    """True for improvised rectilinear grid routes (only horizontal + vertical legs)."""
    pts = _ai_round_route_points(points)
    if len(pts) < 2:
        return False
    for i in range(len(pts) - 1):
        dx = abs(pts[i + 1][0] - pts[i][0])
        dy = abs(pts[i + 1][1] - pts[i][1])
        if dx > 1e-9 and dy > 1e-9:
            return False
    return len(pts) >= 2


def _ai_random_point_near_population_cell(rng: random.Random, x, y) -> tuple[float, float]:
    """Random coordinate at hundredths precision within one grid unit of a population cell."""
    return _ai_jitter_population_anchor(rng, x, y)


def _ai_jitter_population_anchor(rng: random.Random, x, y) -> tuple[float, float]:
    """Hundredth-precision anchor jitter using randint + random.random (year-1 OSM openers)."""
    return _ai_round_grid_point((
        float(x) + (rng.randint(0, 99) + rng.random()) / 100.0,
        float(y) + (rng.randint(0, 99) + rng.random()) / 100.0,
    ))


def _ai_first_turn_population_point_rng(ops, player, current_year: int) -> random.Random:
    """Deterministic RNG stream for one AI's year-1 population anchors."""
    gs = _get_game_seed(ops)
    pid = _player_id_int(player)
    seed = (gs ^ pid * 0x9E3779B9 ^ int(current_year) * 2654435761 ^ 0x534958) & 0xFFFFFFFF
    return random.Random(seed)


AI_FIRST_LINE_HOTSPOT_RADIUS_GRID = 2.5
# Share of an area's appeal that remains with 0, 1, 2, 3+ competing lines already there.
AI_FIRST_LINE_COMPETITION_FACTORS = (1.0, 0.6, 0.25, 0.08)


def _ai_first_line_hotspot_pool(ops, game_map, pool: list, rng: random.Random) -> list:
    """Population anchors around the best first-line area.

    Area appeal = population within AI_FIRST_LINE_HOTSPOT_RADIUS_GRID of a cell, scaled down
    by how many existing or queued lines already run through that area.
    """
    if len(pool) < 2:
        return []
    radius = AI_FIRST_LINE_HOTSPOT_RADIUS_GRID
    r2 = radius * radius
    buckets: dict = {}
    for (x, y), pop in pool:
        buckets.setdefault((int(x // radius), int(y // radius)), []).append((x, y, pop))

    def _nearby(x, y):
        bx, by = int(x // radius), int(y // radius)
        for cx in (bx - 1, bx, bx + 1):
            for cy in (by - 1, by, by + 1):
                for px, py, pop in buckets.get((cx, cy), ()):
                    if (px - x) ** 2 + (py - y) ** 2 <= r2:
                        yield px, py, pop

    try:
        routes = _get_existing_line_routes_for_overlap(ops, game_map) or []
    except Exception:
        routes = []
    route_pts = []
    for route in routes:
        pts = []
        for p in route:
            try:
                pts.append((float(p[0]), float(p[1])))
            except (TypeError, ValueError, IndexError):
                continue
        if pts:
            route_pts.append(pts)

    def _competition(x, y) -> int:
        n = 0
        for pts in route_pts:
            if any((px - x) ** 2 + (py - y) ** 2 <= r2 for px, py in pts):
                n += 1
        return n

    factors = AI_FIRST_LINE_COMPETITION_FACTORS
    density = sorted(
        ((sum(p for _x, _y, p in _nearby(x, y)), x, y) for (x, y), _pop in pool),
        reverse=True,
    )
    best = None
    for dens, x, y in density[:60]:  # competition only matters among the densest areas
        factor = factors[min(_competition(x, y), len(factors) - 1)] if route_pts else 1.0
        score = dens * factor * (1.0 + 0.05 * rng.random())
        if best is None or score > best[0]:
            best = (score, x, y)
    if best is None:
        return []
    _score, hx, hy = best
    return [((x, y), pop) for x, y, pop in _nearby(hx, hy)]


def _ai_top_population_anchor_quota(count: int) -> int:
    """How many of ``count`` sampled anchors must come from the top population cells."""
    import math
    return min(count, math.ceil(count * AI_TOP_POPULATION_ANCHOR_SHARE - 1e-9))


def _ai_top_population_cells(pool: list) -> list:
    """The most populous AI_TOP_POPULATION_FRACTION of ``pool`` ((cell, pop) pairs), at least one."""
    import math
    if not pool:
        return []
    n = max(1, math.ceil(len(pool) * AI_TOP_POPULATION_FRACTION))
    return sorted(pool, key=lambda item: -item[1])[:n]


def _ai_first_turn_population_points(
    ops,
    player,
    game_map,
    *,
    min_pop: int = 1,
) -> list:
    """The population anchors of one AI for year-1 OSM pair routing (deterministic per game,
    player and search: a search that found no line is followed by one from other places)."""
    current_year = ops.get_year() if ops and hasattr(ops, 'get_year') else 1830
    rng = _ai_first_turn_population_point_rng(ops, player, current_year)
    searches = int(getattr(player, '_ai_first_line_searches', 0) or 0)
    player._ai_first_line_searches = searches + 1
    if searches:
        rng.seed(rng.random() + searches)
    pool = _ai_qualifying_population_cells(game_map, min_pop)
    if not pool:
        return []
    # First lines go where people are: keep only anchors around the densest area that is
    # not already crowded with other companies' lines.
    top_cells = _ai_top_population_cells(pool)
    hotspot_pool = _ai_first_line_hotspot_pool(ops, game_map, pool, rng)
    if len(hotspot_pool) >= 2:
        pool = hotspot_pool
    target = min(AI_FIRST_TURN_POPULATION_POINT_COUNT, len(pool))
    # Most anchors come from the map's top population cells, preferring those in the hotspot.
    top_quota = _ai_top_population_anchor_quota(target)
    pool_cells = {c for c, _p in pool}
    top_local = [item for item in top_cells if item[0] in pool_cells]
    top_pool = top_local if len(top_local) >= top_quota else top_cells
    out = []
    out_seen = set()
    attempts = 0
    weights = [max(1, p) for _c, p in pool]
    top_weights = [max(1, p) for _c, p in top_pool]
    while len(out) < target and attempts < target * 30:
        attempts += 1
        if len(out) < top_quota and attempts < top_quota * 30:
            cell, _pop = rng.choices(top_pool, weights=top_weights, k=1)[0]
        else:
            idx = rng.choices(range(len(pool)), weights=weights, k=1)[0]
            cell, _pop = pool[idx]
        pt = _ai_jitter_population_anchor(rng, cell[0], cell[1])
        if pt in out_seen:
            continue
        out_seen.add(pt)
        pop_at = _ai_population_at_anchor(game_map, pt[0], pt[1])
        if pop_at < min_pop:
            continue
        out.append((pt, int(pop_at)))
    return out


def _ai_first_turn_pick_point_pair(
    candidates: list,
    rng: random.Random,
    current_year: int,
) -> Optional[tuple]:
    """Pick exactly one unordered pair from population anchor candidates.

    A specialist company prefers a pair no farther apart than its specialty's longest line.
    """
    n = len(candidates)
    if n < 2:
        return None
    spec_min, spec_max = _ai_turn_length_bounds(_AI_TURN_MAP, current_year)
    if spec_max is not None:
        def _dist(a, b):
            return math.hypot(candidates[a][0][0] - candidates[b][0][0],
                              candidates[a][0][1] - candidates[b][0][1])
        within_max = [(a, b) for a in range(n) for b in range(a + 1, n) if _dist(a, b) <= spec_max]
        # Prefer pairs long enough for the specialty too (commuter rail: long lines).
        long_enough = [(a, b) for a, b in within_max if spec_min is None or _dist(a, b) >= spec_min]
        fitting = long_enough or within_max
        if fitting:
            a, b = fitting[rng.randint(0, len(fitting) - 1)]
            (p1, pop1), (p2, pop2) = candidates[a], candidates[b]
            return p1, p2, pop1, pop2
    i = rng.randint(0, n - 1)
    j = rng.randint(0, n - 2)
    if j >= i:
        j += 1
    (p1, pop1), (p2, pop2) = candidates[i], candidates[j]
    return p1, p2, pop1, pop2


def _ai_min_population(ops) -> int:
    """Least population a line endpoint must have (the game's ``ai_min_population``)."""
    game = ops.get_game() if ops is not None and hasattr(ops, 'get_game') else None
    try:
        return max(1, int(getattr(game, 'ai_min_population', 100) or 100)) if game is not None else 100
    except (TypeError, ValueError):
        return 100


def _ai_qualifying_population_cells(game_map, min_pop: int) -> list:
    """Every population cell that qualifies as a line endpoint right away: (cell, population)
    for the cells with at least ``min_pop`` people (deleted points excluded). Endpoint searches
    draw their random points from this set only."""
    pop_map = getattr(game_map, 'population', None) or {}
    deleted = getattr(game_map, '_deleted_population_points', set()) or set()
    min_pop = max(1, int(min_pop or 1))
    pool = []
    seen = set()
    for (x, y), pop in pop_map.items():
        if pop < min_pop or (x, y) in deleted:
            continue
        cell = _ai_round_grid_point((x, y))
        if cell in seen:
            continue
        seen.add(cell)
        pool.append((cell, int(pop)))
    return pool


def _ai_qualifying_anchor(rng: random.Random, game_map, cell, min_pop: int, jitter=None):
    """(point, population) for an endpoint at a qualifying cell: a random spot near it whose
    population (as the build rules count it) still meets ``min_pop``, else the cell itself;
    None when even the cell does not qualify by that count."""
    jitter = jitter or _ai_random_point_near_population_cell
    for _try in range(3):
        pt = jitter(rng, cell[0], cell[1])
        pop_at = _ai_population_at_anchor(game_map, pt[0], pt[1])
        if pop_at >= min_pop:
            return pt, int(pop_at)
    pt = _ai_round_grid_point((float(cell[0]), float(cell[1])))
    pop_at = _ai_population_at_anchor(game_map, pt[0], pt[1])
    return (pt, int(pop_at)) if pop_at >= min_pop else None


def _ai_random_population_build_candidates(
    game_map, rng: random.Random, count: int = 20, *, min_pop: int = 1, top_fraction: float = None,
) -> list:
    """Return ``count`` random population anchors (hundredths precision).

    Draws at random from the cells that qualify right away (population at least ``min_pop``,
    see _ai_qualifying_population_cells), then places each anchor at a random hundredth-precision
    spot near its cell that still qualifies. ``top_fraction`` (e.g. 0.10 for in-city rail)
    limits the draw to that share of the most populated qualifying cells.
    """
    pool = _ai_qualifying_population_cells(game_map, min_pop)
    if not pool:
        return []
    if top_fraction:
        pool.sort(key=lambda item: item[1], reverse=True)
        pool = pool[:max(2, int(len(pool) * float(top_fraction)))]
    if len(pool) <= count:
        selected = list(pool)
        rng.shuffle(selected)
    else:
        # At least AI_TOP_POPULATION_ANCHOR_SHARE of the anchors are top population cells.
        top = _ai_top_population_cells(pool)
        selected = rng.sample(top, min(_ai_top_population_anchor_quota(count), len(top)))
        chosen = {cell for cell, _pop in selected}
        rest = [item for item in pool if item[0] not in chosen]
        selected += rng.sample(rest, count - len(selected))
        rng.shuffle(selected)
    out = []
    out_seen = set()
    for cell, _pop in selected:
        anchor = _ai_qualifying_anchor(rng, game_map, cell, min_pop)
        if anchor is None or anchor[0] in out_seen:
            continue
        out_seen.add(anchor[0])
        out.append(anchor)
    return out


def _ai_extension_population_candidates(
    game_map, rng: random.Random, count: int, base, direction, *, min_pop: int,
    min_dist: float = 1.0, max_dist: float = 25.0, exclude=None,
) -> list:
    """Random extension targets drawn from the set of every qualifying population cell (at least
    ``min_pop`` people) that lies ahead of the line end (``direction`` from ``base``) and between
    ``min_dist`` and ``max_dist`` from it. Returns [(point, population)]."""
    exclude = exclude or set()
    pool = []
    for cell, pop in _ai_qualifying_population_cells(game_map, min_pop):
        if (round(float(cell[0]), 2), round(float(cell[1]), 2)) in exclude:
            continue
        dist = math.hypot(float(cell[0]) - base[0], float(cell[1]) - base[1])
        if dist < min_dist or dist > max_dist:
            continue
        if not _ai_point_in_extension_direction(base, cell, direction):
            continue
        pool.append((cell, pop))
    if not pool:
        return []
    picked = rng.sample(pool, min(int(count), len(pool)))
    out = []
    seen = set()
    for cell, _pop in picked:
        anchor = _ai_qualifying_anchor(rng, game_map, cell, min_pop)
        if anchor is None or anchor[0] in seen:
            continue
        seen.add(anchor[0])
        out.append(anchor)
    return out


def _ai_line_endpoint_direction(route_pts: list, extend_from_end: bool) -> Optional[tuple[float, float]]:
    """Unit vector for the direction the line was going at an endpoint: from the point about
    AI_EXTENSION_DIRECTION_LOOKBACK_GRID back along the line to the end (the last segment alone
    is often a short jog around a street corner)."""
    from game_presets import AI_EXTENSION_DIRECTION_LOOKBACK_GRID
    if len(route_pts) < 2:
        return None
    pts = list(route_pts) if extend_from_end else list(reversed(route_pts))
    bx, by = float(pts[-1][0]), float(pts[-1][1])
    ax, ay = float(pts[-2][0]), float(pts[-2][1])
    travelled = 0.0
    for i in range(len(pts) - 2, -1, -1):
        px, py = float(pts[i][0]), float(pts[i][1])
        qx, qy = float(pts[i + 1][0]), float(pts[i + 1][1])
        travelled += math.hypot(qx - px, qy - py)
        ax, ay = px, py
        if travelled >= float(AI_EXTENSION_DIRECTION_LOOKBACK_GRID):
            break
    dx, dy = bx - ax, by - ay
    mag = math.hypot(dx, dy)
    if mag <= 1e-9:
        return None
    return (dx / mag, dy / mag)


def _ai_point_in_extension_direction(
    base: tuple[float, float],
    target: tuple[float, float],
    direction: tuple[float, float],
    *,
    min_dot: float = None,
) -> bool:
    """True when target lies in the same general direction as ``direction`` from ``base``: within
    AI_EXTENSION_MAX_TURN_DEGREES of the way the line was going."""
    if min_dot is None:
        from game_presets import AI_EXTENSION_MAX_TURN_DEGREES
        min_dot = math.cos(math.radians(float(AI_EXTENSION_MAX_TURN_DEGREES)))
    dx = float(target[0]) - float(base[0])
    dy = float(target[1]) - float(base[1])
    mag = math.hypot(dx, dy)
    if mag <= 1e-9:
        return False
    dot = (dx / mag) * direction[0] + (dy / mag) * direction[1]
    return dot >= min_dot


def _population_cache_signature(game_map) -> tuple:
    """Cheap invalidation key when population points are added/removed (not when values change in-place)."""
    pop = getattr(game_map, 'population', None) or {}
    deleted = getattr(game_map, '_deleted_population_points', None) or set()
    return (len(pop), len(deleted))


def _compute_population_points_sorted_by_population(game_map, max_points: int = None) -> list:
    """Get buildable population points ordered from highest to lowest population.
    Returns list of ((x, y), pop). Map-agnostic. Uses nlargest when capped (O(n) vs O(n log n) sort)."""
    points = []
    if hasattr(game_map, 'population') and game_map.population:
        deleted = getattr(game_map, '_deleted_population_points', set()) or set()
        # Skip is_point_in_buildable_area - points in population are already buildable (avoids 700+ file reads on large maps)
        items = [((x, y), pop) for (x, y), pop in game_map.population.items() if pop > 0 and (x, y) not in deleted]
        if max_points and len(items) > max_points:
            import heapq
            points = heapq.nlargest(max_points, items, key=lambda p: p[1])
        else:
            points = sorted(items, key=lambda p: p[1], reverse=True)
    if not points and hasattr(game_map, 'width') and hasattr(game_map, 'height'):
        w, h = game_map.width, game_map.height
        for x in [0, w // 4, w // 2, 3 * w // 4, w]:
            for y in [0, h // 4, h // 2, 3 * h // 4, h]:
                if x <= w and y <= h:
                    points.append(((x, y), 100))
    return points


def _get_population_points_sorted_by_population(game_map, max_points: int = None) -> list:
    """Same as :func:`_compute_population_points_sorted_by_population` but cached per map signature.

    Multiple AIs in one year reuse the same top-N list without re-sorting the full population dict."""
    sig = _population_cache_signature(game_map)
    cache = getattr(game_map, '_ai_pop_points_sorted_cache', None)
    if not isinstance(cache, dict):
        cache = {}
    key = (max_points, sig)
    if key in cache:
        return cache[key]
    out = _compute_population_points_sorted_by_population(game_map, max_points=max_points)
    cache[key] = out
    try:
        setattr(game_map, '_ai_pop_points_sorted_cache', cache)
    except Exception:
        pass
    return out


def _best_osm_turn1_pair_from_top_population(
    game_map,
    quick_points: list,
    budget: float,
    max_index: int,
    preset_name: str,
) -> Optional[tuple]:
    """Best (score, p1, p2, dist, cost, elev_levels) for OSM turn-1 pair build, or None.

    Score = (pop_i * pop_j) / distance. Preset population is checked **once per point** (not per pair).
    When NumPy is installed, uses pairwise distance / score matrices for speed on larger candidate sets."""
    if not quick_points or len(quick_points) < 2:
        return None
    n = min(max_index, len(quick_points))
    valid = []  # (fx, fy, pop)
    for idx in range(n):
        (x, y), pop = quick_points[idx]
        if (pop or 0) <= 0:
            continue
        fx, fy = float(x), float(y)
        if _ai_population_at_anchor(game_map, fx, fy) <= 0:
            continue
        valid.append((fx, fy, float(pop)))
    m = len(valid)
    if m < 2:
        return None
    u_cost = 225 * 1.5
    min_len = max(MIN_LINE_LENGTH_GRID, MIN_STATION_SPACING_GRID)

    def _finish_best(i: int, j: int, dij: float, sc: float) -> tuple:
        p1 = (valid[i][0], valid[i][1])
        p2 = (valid[j][0], valid[j][1])
        cost = max(15, int(dij * u_cost))
        elev = _get_safe_elevation_levels([p1, p2], game_map, preset_name or '', base='street', year=int(ops.get_year()))
        return (sc, p1, p2, dij, cost, elev)

    # Optional NumPy: full pairwise distance/score via broadcasting (same ordering as nested loops for ties).
    if m >= 2:
        try:
            import numpy as np  # type: ignore[import-untyped]
            xs = np.array([t[0] for t in valid], dtype=np.float64)
            ys = np.array([t[1] for t in valid], dtype=np.float64)
            pops = np.array([t[2] for t in valid], dtype=np.float64)
            dx = xs[:, None] - xs[None, :]
            dy = ys[:, None] - ys[None, :]
            dist = np.sqrt(dx * dx + dy * dy)
            scores = (pops[:, None] * pops[None, :]) / np.maximum(0.1, dist)
            ii, jj = np.triu_indices(m, k=1)
            dij = dist[ii, jj]
            scv = scores[ii, jj]
            # Match Python: cost = max(15, int(dij * u_cost)) for positive dij*u_cost
            costs = np.maximum(15, (dij * u_cost).astype(np.int64))
            mask = (dij >= min_len) & (dij > 1e-9) & (costs <= budget)
            if np.any(mask):
                cand = np.where(mask, scv, -np.inf)
                k = int(np.argmax(cand))
                if bool(mask[k]):
                    i, j = int(ii[k]), int(jj[k])
                    return _finish_best(i, j, float(dij[k]), float(scv[k]))
            return None
        except Exception:
            pass

    best = None
    best_sc = -1.0
    for i in range(m):
        for j in range(i + 1, m):
            dij = math.hypot(valid[j][0] - valid[i][0], valid[j][1] - valid[i][1])
            if dij < min_len:
                continue
            cost = max(15, int(dij * u_cost))
            if cost > budget:
                continue
            sc = (valid[i][2] * valid[j][2]) / max(0.1, dij)
            if sc > best_sc:
                best_sc = sc
                best = _finish_best(i, j, dij, sc)
    return best


# Backward compatibility alias
def _get_population_points(game_map, max_points: int = None) -> list:
    return _get_population_points_sorted_by_population(game_map, max_points)


# Max create_line_complete attempts per AI turn (build more lines)
_MAX_LINE_CREATE_ATTEMPTS = 3
# All AI lines must be more than 500m (0.55 grid units when 1 unit ≈ 1km); MIN_LINE_LENGTH_GRID set above.
# AI's first line must be at least 1km and at most 2km (smaller = faster build; extend later)
MIN_FIRST_LINE_LENGTH_GRID = 1.0


def _line_complete_station_count(line) -> int:
    """Built (completed) stations only — excludes stations still in the build queue."""
    if not line or not hasattr(line, 'get_stations'):
        return 0
    return len(line.get_stations() or [])


def _line_has_two_complete_stations(map_lines: dict, line_name: str) -> bool:
    line = map_lines.get(line_name) if map_lines else None
    return _line_complete_station_count(line) >= 2


def _ai_try_assign_trainset_to_line(
    ops, player, game_map, line_name: str, *, require_empty_line: bool = True,
) -> Optional[dict]:
    """Assign an unassigned trainset to a line (first trainset or additional capacity)."""
    map_lines = game_map.get_lines_by_name() if game_map and hasattr(game_map, 'get_lines_by_name') else {}
    line = map_lines.get(line_name)
    if ops is not None and player is not None and hasattr(ops, 'line_is_ready_to_earn'):
        if not ops.line_is_ready_to_earn(line, player):
            return None
    elif not _line_has_two_complete_stations(map_lines, line_name):
        return None
    if not line:
        return None
    vehicles = getattr(line, 'vehicles', None) or []
    if require_empty_line and len(vehicles) > 0:
        return None
    if not require_empty_line and len(vehicles) == 0:
        return None
    if _line_is_ferry(line):
        # Ferry lines run boats, never trains: use a spare boat the company owns.
        return {'line': line_name} if _try_assign_unassigned_ferry_to_line(ops, player, line_name) else None
    from ai_specialties import vehicle_score
    wanted = _ai_line_vehicle_class(line_name, line)
    if require_empty_line and ops is not None and not _ai_owns_free_vehicle_of_class(ops, player, wanted):
        # First train on a line: buy the kind it is meant to run (horse cars for light rail,
        # heavy trains for commuter rail) instead of using a spare of the wrong kind.
        _ai_buy_vehicle_for_line(ops, player, line, wanted, only_matching=True)
    unassigned = list(ops.get_unassigned_trainsets(player) or []) if ops else []
    if not unassigned:
        return None
    unassigned.sort(key=lambda t: -vehicle_score(wanted, t, 1))
    ts = None
    for candidate in unassigned:
        if _pick_best_line_for_trainset(ops, player, candidate, [line_name]) == line_name:
            ts = candidate
            break
    # (then the others: one may be in the workshop, or need a wire the line does not have)
    for candidate in ([ts] if ts is not None else []) + [t for t in unassigned if t is not ts]:
        if not _ai_trainset_can_run(ops, candidate, line):
            continue
        try:
            _ai_assign_move(ops, player, 'trainset', trainset=candidate, line_name=line_name)
            return {'line': line_name}
        except Exception:
            return None
    return None


def _ai_trainset_can_run(ops, trainset, line) -> bool:
    """Whether a spare train can go on the line now: not in the workshop, and the line has the
    wire or third rail it needs."""
    loco = getattr(trainset, 'locomotive', None)
    return not (ops.trainset_in_maintenance(trainset)
                or (getattr(loco, 'needs_overhead_wire', False) and not getattr(line, 'has_overhead_wire', False))
                or (getattr(loco, 'needs_third_rail', False) and not getattr(line, 'has_third_rail', False)))


# A line that turned riders away last year gets up to this many extra vehicles in one turn.
AI_FULL_LINE_MAX_NEW_VEHICLES = 8
# Crowding counts as a full line once the riders it put off reach this share of the line's riders.
AI_CROWDING_RELIEF_MIN_SHARE = 0.10
# Cash the company keeps when buying capacity for full lines.
AI_FULL_LINE_CASH_RESERVE = 5000
# A line whose timetable already runs as often as its vehicles allow gets more vehicles when the
# extra riders' fares would beat their cost (_ai_best_service_growth; more service brings more
# riders, not only room for the ones it has): up to AI_SERVICE_GROWTH_MAX_NEW_VEHICLES a turn,
# until its peak service reaches AI_SERVICE_GROWTH_TARGET_PEAK trains an hour.
AI_SERVICE_GROWTH_MAX_NEW_VEHICLES = 4
AI_SERVICE_GROWTH_TARGET_PEAK = 8.0
# Riders wait for a line only if it comes often; a line run rarely loses riders to walking. For a
# line running below AI_SERVICE_GROWTH_TARGET_PEAK at the peak the company compares running its own
# vehicles as often as they can go with doing so and adding each number of vehicles up to
# AI_SERVICE_GROWTH_MAX_NEW_VEHICLES, and picks the one that adds the most profit: the extra riders'
# fares (ridership model) must beat the extra running costs, vehicle upkeep, engineers and a share of
# the vehicles' price (1 / AI_SERVICE_TRIAL_PAYBACK_YEARS a year) by AI_SERVICE_TRIAL_MARGIN. The new
# service is then not cut for AI_SERVICE_TRIAL_YEARS years, so riders have time to come.
# The model is least sure of lines that hardly run: it never counts on more than
# AI_SERVICE_MAX_RIDER_GROWTH times last year's riders.
AI_SERVICE_MAX_RIDER_GROWTH = 8.0
# A company that made money last year keeps this share of a year's costs when it buys vehicles for
# more service (its fares pay the rest); one that lost money keeps the whole year.
AI_GROWTH_RESERVE_SHARE_PROFITABLE = 0.33
AI_SERVICE_TRIAL_PAYBACK_YEARS = 5
AI_SERVICE_TRIAL_MARGIN = 1.2
AI_SERVICE_TRIAL_YEARS = 2


def _ai_spare_railcar_for(ops, player, trainset):
    """A spare railcar in the company's inventory that fits this trainset, or None."""
    loco = getattr(trainset, 'locomotive', None)
    spares = list(getattr(player, 'railcars', None) or [])
    fits = ops._compatible_railcars_for_trainset_locomotive(loco, spares) if hasattr(
        ops, '_compatible_railcars_for_trainset_locomotive') else spares
    return max(fits, key=lambda c: int(getattr(c, 'capacity', 0) or 0)) if fits else None


def _ai_buy_railcar_for(ops, player, trainset, reserve: int):
    """Buy the marketplace railcar with the most seats per dollar that fits this trainset.
    Returns the railcar (now in the company's inventory) or None."""
    from vehicle import Railcar
    loco = getattr(trainset, 'locomotive', None)
    assoc = getattr(loco, 'associated_railcar_name', None)
    year = ops.get_year()
    try:
        items = ops.game.get_marketplace().get_available_items(year) or []
    except Exception:
        return None
    offers = []
    for sale in items:
        car = sale.get_item() if hasattr(sale, 'get_item') else None
        if not isinstance(car, Railcar):
            continue
        if assoc and car.name != assoc:
            continue
        if int(getattr(car, 'year_introduced', 0) or 0) > year:
            continue
        try:
            price = ops.get_effective_marketplace_price_for_player(player, sale.get_price(year))
        except Exception:
            continue
        if price + reserve > ops.get_player_money(player):
            continue
        seats = float(getattr(car, 'capacity', 0) or 0)
        if seats <= 0 or sale.get_quantity_available() <= 0:
            continue
        offers.append((-seats / max(1.0, float(price)), price, id(sale), sale, car.name))
    for _key, _price, _id, sale, name in sorted(offers, key=lambda o: o[:3]):
        before = list(getattr(player, 'railcars', None) or [])
        try:
            ops.submit_move(player, 'buy_vehicle', sale_item=sale)
        except Exception:
            continue
        new = [c for c in (getattr(player, 'railcars', None) or []) if all(c is not b for b in before)]
        if new:
            return new[-1]
        same = [c for c in (getattr(player, 'railcars', None) or []) if c.name == name]
        return same[-1] if same else None
    return None


def _ai_extension_cost(ops, game_map, line_name, additional_points, extend_from_end, full_pts,
                       preset_name, estimate: int) -> int:
    """What the extension will really cost (what a human pays: Operations.calculate_extend_cost),
    or ``estimate`` times the construction multiplier if that cannot be worked out."""
    try:
        elev = _get_safe_elevation_levels(full_pts, game_map, preset_name or '', base='street', year=int(ops.get_year()))
        elev = _ai_track_levels(ops, None, 'extend_line', {
            'line_name': line_name, 'additional_points': additional_points,
            'extend_from_end': extend_from_end, 'elevation_levels': elev})
        return int(ops.calculate_extend_cost(line_name, additional_points, extend_from_end, elev)['cost'])
    except ValueError:
        return 10 ** 12   # the extension breaks a building rule: never affordable
    except Exception:
        from game_presets import LINE_CONSTRUCTION_COST_MULTIPLIER
        return int(estimate * LINE_CONSTRUCTION_COST_MULTIPLIER * _ai_line_cost_factor(False))


def _ai_fill_trainsets_with_railcars(ops, player, line, reserve: int) -> int:
    """Add railcars to every trainset on the line until each pulls its maximum. Returns cars added."""
    from vehicle import Trainset
    added = 0
    for ts in list(getattr(line, 'vehicles', None) or []):
        if not isinstance(ts, Trainset):
            continue
        loco = getattr(ts, 'locomotive', None)
        if not loco or not getattr(loco, 'can_have_railcars', False) or getattr(ts, 'self_contained', False):
            continue  # (a multiple unit's size was fixed when it was bought)
        max_cars = loco.max_cars if loco.max_cars is not None else Trainset.DEFAULT_MAX_RAILCARS
        while len(ts.cars) < max_cars:
            car = _ai_spare_railcar_for(ops, player, ts) or _ai_buy_railcar_for(ops, player, ts, reserve)
            if car is None:
                break
            try:
                ops.submit_move(player, 'add_railcar', trainset=ts, railcar=car)
            except Exception:
                break
            added += 1
    return added


def _ai_spare_road_or_water_vehicle(player, game_map, attr: str, cls):
    in_service = {id(v) for lob in (game_map.get_lines_by_name() or {}).values()
                  for v in (getattr(lob, 'vehicles', None) or [])}
    for v in getattr(player, attr, None) or []:
        if isinstance(v, cls) and id(v) not in in_service:
            return v
    return None


def _ai_vehicle_upkeep(vehicle) -> float:
    """What the vehicle's own maintenance costs a year. (A trainset's already counts
    VEHICLE_MAINTENANCE_COST_MULTIPLIER; a bus's or boat's is charged with its line's.)"""
    from game_presets import LINE_UPKEEP_LEVEL, VEHICLE_MAINTENANCE_COST_MULTIPLIER
    from vehicle import Trainset
    if not hasattr(vehicle, 'get_maitnance_costs'):
        return 0.0
    cost = float(vehicle.get_maitnance_costs() or 0)
    return cost if isinstance(vehicle, Trainset) else cost * float(VEHICLE_MAINTENANCE_COST_MULTIPLIER) * LINE_UPKEEP_LEVEL


def _ai_boat_yearly_value(ops, player, line, boat, price: float) -> Optional[float]:
    """What the ferry line should earn a year with this boat added: the fares of the riders the
    ridership model expects at its speed (averaged with the line's other boats) and with its seats,
    less running it at the peak, its upkeep and a share of its price
    (1 / AI_SERVICE_TRIAL_PAYBACK_YEARS). None when the riders cannot be estimated."""
    import ridership_matrix
    from game_presets import (CAPACITY_PERIOD, FERRY_PACE, HOURS_PER_YEAR, SCHEDULE_PERIOD_YEAR_FRACTIONS, speed_fare_multiplier,
                              steady_pace, train_hour_flat_rate)
    from line import vehicle_train_hour_price
    try:
        year = int(ops.get_year())
        route = [tuple(p[:2]) for p in (line.get_route() or [])]
        stops = [(float(st.get_x()), float(st.get_y())) for st in (line.get_stations() or [])]
        fleet = list(getattr(line, 'vehicles', None) or []) + [boat]
        speed = sum(float(getattr(v, 'average_speed', 0) or 0) for v in fleet) / len(fleet)
        fare = float(ops.get_line_fare(line) or 0)
        # (a boat faster than the line's others lets it ask more, a slower one less)
        fare *= (sum(speed_fare_multiplier(getattr(v, 'average_speed', 0)) for v in fleet) / len(fleet)
                 / ops.get_line_fare_multipliers(line)['speed'])
        if len(route) < 2 or len(stops) < 2 or speed <= 0 or fare <= 0:
            return None
        riders = float(ridership_matrix.estimate_planned_route_riders(
            ops, route, year, speed_mph=speed, vehicles=len(fleet), fare=fare, exclude_lines=(line.name,),
            stops=stops, seats=int(boat.get_capacity() or 0), pace=steady_pace(fleet, FERRY_PACE)))
        if riders <= 0:
            return None
        hours = SCHEDULE_PERIOD_YEAR_FRACTIONS.get(CAPACITY_PERIOD, 0) * HOURS_PER_YEAR
        running = hours * vehicle_train_hour_price(boat, ops.game.resource_prices(year), train_hour_flat_rate(year))
        return (riders * fare * ops.fare_keep_share(player, year, against_costs=True)
                - running - _ai_vehicle_upkeep(boat) - float(price) / AI_SERVICE_TRIAL_PAYBACK_YEARS)
    except Exception:
        return None


def _ai_buy_road_or_water_vehicle(ops, player, cls, attr: str, reserve: int, line=None):
    """Buy a bus or boat; returns it or None. A bus: the one with the most seats per dollar. A boat:
    the one the ferry ``line`` should earn the most with, fast ones bringing more riders
    (_ai_boat_yearly_value), or without an estimate the one that moves the most seats a mile an hour
    per dollar. None is bought while the company has a spare one: that one could not be used either
    (for want of an engineer, say)."""
    if _ai_spare_road_or_water_vehicle(player, ops.get_map(), attr, cls) is not None:
        return None
    year = ops.get_year()
    try:
        items = ops.game.get_marketplace().get_available_items(year) or []
    except Exception:
        return None
    offers = []
    for sale in items:
        v = sale.get_item() if hasattr(sale, 'get_item') else None
        if not isinstance(v, cls):
            continue
        if int(getattr(v, 'year_introduced', 0) or 0) > year:
            continue
        try:
            price = ops.get_effective_marketplace_price_for_player(player, sale.get_price(year))
        except Exception:
            continue
        if price + reserve > ops.get_player_money(player):
            continue
        seats = float(getattr(v, 'capacity', 0) or 0)
        if seats > 0 and sale.get_quantity_available() > 0:
            worth = seats / max(1.0, float(price))
            value = None
            if attr == 'ferries':
                worth *= float(getattr(v, 'average_speed', 0) or 0)
                if line is not None:
                    value = _ai_boat_yearly_value(ops, player, line, v, float(price))
            offers.append((-value if value is not None else math.inf, -worth, price, id(sale), sale))
    for *_k, sale in sorted(offers, key=lambda o: o[:4]):
        before = list(getattr(player, attr, None) or [])
        try:
            ops.submit_move(player, 'buy_vehicle', sale_item=sale)
        except Exception:
            continue
        new = [v for v in (getattr(player, attr, None) or []) if all(v is not b for b in before)]
        return new[-1] if new else None
    return None


def _ai_add_vehicle_to_full_line(ops, player, game_map, line_name: str, line, reserve: int, *,
                                 worth_it: bool = False) -> bool:
    """Put one more vehicle on the line (a spare one, else buy one). True if the line got one.
    ``worth_it``: the caller has worked out that it pays with the riders more service brings, so a
    train is not judged again by last year's riders alone (_ai_trainset_purchase_pays)."""
    from vehicle import Bus as BusVehicle, Ferry as FerryVessel
    current_year = ops.get_year()
    before = len(getattr(line, 'vehicles', None) or [])
    if _line_is_bus(line) or _line_is_ferry(line):
        cls, attr = (BusVehicle, 'buses') if _line_is_bus(line) else (FerryVessel, 'ferries')
        v = (_ai_spare_road_or_water_vehicle(player, game_map, attr, cls)
             or _ai_buy_road_or_water_vehicle(ops, player, cls, attr, reserve, line))
        if v is None:
            return False
        try:
            _ai_assign_move(ops, player, 'vehicle', vehicle=v, line_name=line_name)
        except Exception:
            return False
        return len(line.vehicles) > before
    # Rail: each extra train needs a driver (engineer).
    spendable = max(0, int(ops.get_player_money(player)) - reserve)
    _try_rent_engineer_for_assignment(
        ops, player, current_year, spendable, game_map, for_additional_trainset=True,
    )
    wanted = _ai_line_vehicle_class(line_name, line)
    if not _ai_owns_free_vehicle_of_class(ops, player, wanted):
        if int(ops.get_player_money(player)) > reserve:
            _ai_buy_vehicle_for_line(ops, player, line, wanted, worth_it=worth_it)
    _ai_try_assign_trainset_to_line(ops, player, game_map, line_name, require_empty_line=False)
    return len(getattr(line, 'vehicles', None) or []) > before


def _ai_peak_capacity_at_max(ops, line) -> float:
    """Peak seats the line would offer running the most trains/hour its fleet allows (the
    schedule itself is left as it is)."""
    from game_presets import CAPACITY_PERIOD
    saved = dict(getattr(line, 'schedule', None) or {})
    try:
        line.set_schedule_frequency(CAPACITY_PERIOD, line.get_max_frequency_per_hour(CAPACITY_PERIOD))
        return float(ops.get_line_peak_capacity(line) or 0)
    finally:
        line.schedule.clear()
        line.schedule.update(saved)


def _ai_unmet_riders(ops) -> dict:
    """Riders each line lost last year for want of room: those full trains turned away, plus
    those crowding put off once that is at least AI_CROWDING_RELIEF_MIN_SHARE of its riders."""
    turned = dict(getattr(ops, 'last_turned_away_riders', None) or {})
    crowded = dict(getattr(ops, 'last_crowded_riders', None) or {})
    period_riders = dict(getattr(ops, 'last_line_period_riders', None) or {})
    unmet = {}
    for ln in set(turned) | set(crowded):
        lost = float(turned.get(ln, 0) or 0)
        put_off = float(crowded.get(ln, 0) or 0)
        riders = sum(float(v or 0) for v in (period_riders.get(ln) or {}).values())
        if put_off > 0 and put_off >= AI_CROWDING_RELIEF_MIN_SHARE * riders:
            lost += put_off
        if lost > 0:
            unmet[ln] = lost
    return unmet


def _ai_relieve_full_lines(ops, player, game_map) -> list:
    """Lines that turned riders away last year (ops.last_turned_away_riders), or whose crowding
    put off many would-be riders (ops.last_crowded_riders, see _ai_unmet_riders), where those
    riders' fares would pay more than another vehicle costs a year, get the capacity that pays
    and the company can afford: railcars on every trainset up to its maximum, then extra
    vehicles (each filled with railcars), and the most trains/hour the fleet allows at the peak
    (the only period that limits riders). Returns a summary per line."""
    from game_presets import CAPACITY_PERIOD, RIDERSHIP_CAPACITY_RIDER_MULTIPLIER, ridership_period_share
    turned = _ai_unmet_riders(ops)
    if not turned or not game_map:
        return []
    map_lines = game_map.get_lines_by_name() or {}
    own = [ln for ln in player.get_line_names() if turned.get(ln, 0) > 0 and map_lines.get(ln)]
    own.sort(key=lambda ln: -int(turned.get(ln, 0)))
    reserve = AI_FULL_LINE_CASH_RESERVE
    summary = []
    for ln in own:
        if _ai_turn_time_low(ops, 10.0):
            break
        line = map_lines[ln]
        if not getattr(line, 'vehicles', None):
            continue
        # More seats only when the riders turned away would pay more than another vehicle costs
        # a year (its share of running the line, and its upkeep): more profit, not just more riders.
        # (fares count after income tax; a new vehicle needs an engineer too)
        fare = float(ops.get_line_fare(line) or 0) * ops.fare_keep_share(player, against_costs=True)
        vehicle_cost = _ai_vehicle_year_cost(ops, line)
        if _ai_spare_engineers(ops, player) <= 0:
            vehicle_cost += _ai_engineer_annual_cost(ops, int(ops.get_year()), player)
        if float(turned[ln]) * fare <= vehicle_cost:
            continue
        cars = _ai_fill_trainsets_with_railcars(ops, player, line, reserve)
        # Peak seats still missing: the riders lost at the peak, each counted 3 times.
        missing = (float(turned[ln]) * ridership_period_share(CAPACITY_PERIOD, ops.get_year())
                   * RIDERSHIP_CAPACITY_RIDER_MULTIPLIER)
        added_vehicles = 0
        per_rider_seats = max(1e-9, ridership_period_share(CAPACITY_PERIOD, ops.get_year())
                              * RIDERSHIP_CAPACITY_RIDER_MULTIPLIER)
        for _ in range(AI_FULL_LINE_MAX_NEW_VEHICLES):
            if missing <= 0 or int(ops.get_player_money(player)) <= reserve:
                break
            if (missing / per_rider_seats) * fare <= vehicle_cost:
                break   # (the riders still turned away would not pay for another vehicle)
            seats_before = max(float(ops.get_line_peak_capacity(line) or 0), _ai_peak_capacity_at_max(ops, line))
            if not _ai_add_vehicle_to_full_line(ops, player, game_map, ln, line, reserve):
                break
            cars += _ai_fill_trainsets_with_railcars(ops, player, line, reserve)
            gained = _ai_peak_capacity_at_max(ops, line) - seats_before
            added_vehicles += 1
            if gained <= 0:
                break  # the line cannot run more often (e.g. a full busway)
            missing -= gained
        # Run as many trains as the fleet allows at the peak (set at the end of the turn).
        _ai_set_schedule(ops, line, CAPACITY_PERIOD, AI_SCHEDULE_MAX)
        if cars or added_vehicles:
            summary.append({'line': ln, 'railcars': cars, 'vehicles': added_vehicles,
                            'peak': float(line.get_max_frequency_per_hour(CAPACITY_PERIOD) or 0)})
    return summary


def _ai_train_rent(ops, line, year: int = None) -> float:
    """What one more train on the line pays other companies for their track a year, next to its other
    costs (of which some AIs pay only a share: ai_expense_multiplier; rent is paid in full)."""
    from operations import ai_expense_multiplier
    rent = float(ops.train_track_rent(line, year))
    return rent / max(0.1, ai_expense_multiplier(getattr(line, 'owner', None))) if rent else 0.0


def _ai_vehicle_year_cost(ops, line) -> float:
    """What one more vehicle on the line costs a year: its share of running the line's timetable
    (fuel, crew and upkeep by the train-hour) and its own upkeep."""
    n = max(1, len(getattr(line, 'vehicles', None) or []))
    try:
        run = float(ops.get_line_operating_cost(line) or 0) / n
    except Exception:
        run = 0.0
    sample = (getattr(line, 'vehicles', None) or [None])[0]
    try:
        upkeep = _ai_vehicle_upkeep(sample)
        upkeep += ops.train_line_upkeep(sample, line=line) + _ai_train_rent(ops, line)
    except Exception:
        upkeep = 0.0
    return run + upkeep


def ai_timetable_gain(ops, line, period: str, current: float, proposed: float,
                      period_revenue: float, price_per_train_hour: float, hours: float) -> float:
    """Profit a year the line gains in ``period`` by running ``proposed`` trains/hour instead of
    ``current``: the extra fares (last year's fares in the period scaled by how many more riders
    the ridership model expects with the vehicles the new timetable keeps busy) less the extra
    running cost (train-hours times their price). Negative when it would not pay."""
    busy_now = float(line.busy_vehicles(period, current))
    busy_new = float(line.busy_vehicles(period, proposed))
    extra_cost = max(0.0, busy_new - busy_now) * float(hours) * float(price_per_train_hour)
    if busy_new <= busy_now + 1e-9:
        return 0.0
    now = _ai_line_riders_with_vehicles(ops, line, max(busy_now, 1e-3))
    more = _ai_line_riders_with_vehicles(ops, line, busy_new)
    if now <= 0 or more <= now:
        return -extra_cost
    return float(period_revenue) * (more / now - 1.0) - extra_cost


def ai_timetable_cut_loss(ops, line, period: str, current: float, cut: float,
                          period_revenue: float, price_per_train_hour: float, hours: float) -> float:
    """Profit a year the line loses in ``period`` by running only ``cut`` trains/hour instead of
    ``current``: the fares of the riders the ridership model expects to leave, less the running
    cost saved. Negative when the cut pays."""
    busy_now = float(line.busy_vehicles(period, current))
    busy_cut = float(line.busy_vehicles(period, cut))
    saved = max(0.0, busy_now - busy_cut) * float(hours) * float(price_per_train_hour)
    now = _ai_line_riders_with_vehicles(ops, line, busy_now)
    if now <= 0:
        return -saved
    left = min(1.0, _ai_line_riders_with_vehicles(ops, line, max(busy_cut, 1e-3)) / now)
    return float(period_revenue) * (1.0 - left) - saved


def _ai_line_service_return(ops, line_name: str, line) -> float:
    """What last year's riders paid on the line for each dollar its trains cost to run then
    (0 when unknown)."""
    try:
        history = ops._year_end_history()
        last = history.get(max(history)) if history else None
    except Exception:
        last = None
    riders = int(((last or {}).get('ridership') or {}).get(line_name, 0) or 0)
    if riders <= 0:
        return 0.0
    try:
        revenue = riders * float(ops.get_line_fare(line) or 0)
        cost = float(ops.get_line_operating_cost(line) or 0)
    except Exception:
        return 0.0
    if cost <= 0:
        return 0.0
    return revenue / cost


def _ai_growth_cash_reserve(ops, player) -> float:
    """Money the company keeps when it buys vehicles for more service: a year of its costs
    (taxes, upkeep, workers and running its trains), or AI_GROWTH_RESERVE_SHARE_PROFITABLE of it when
    it made money last year; at least AI_FULL_LINE_CASH_RESERVE."""
    year = int(ops.get_year())
    try:
        costs = float(ops.estimate_annual_costs_for_player(player, year + 1) or 0)
    except Exception:
        costs = 0.0
    try:
        costs += float(ops.game.calc_resource_costs(player, year, line_parts=ops.line_service_parts) or 0)
    except Exception:
        pass
    if float(getattr(player, 'last_year_net', 0) or 0) > 0:
        costs *= AI_GROWTH_RESERVE_SHARE_PROFITABLE
    return max(float(AI_FULL_LINE_CASH_RESERVE), costs)


def _ai_cheapest_vehicle_price(ops, player, line_name: str, line) -> float:
    try:
        offers = _ai_vehicle_offers(ops, player, line, _ai_line_vehicle_class(line_name, line), budget_share=1.0)
        prices = [float(ops.get_effective_marketplace_price_for_player(player, o.get_price(ops.get_year())))
                  for o in offers]
        return min(prices) if prices else 0.0
    except Exception:
        return 0.0


def _ai_line_riders_with_vehicles(ops, line, vehicles: float) -> float:
    """Riders a year the ridership model expects the line to carry with ``vehicles`` vehicles
    running all day at its stations and its vehicles' speed (0 when it cannot be estimated)."""
    import ridership_matrix
    route = [tuple(p[:2]) for p in (line.get_route() or [])]
    stops = [(float(st.get_x()), float(st.get_y())) for st in (line.get_stations() or [])]
    speed = _ai_line_speed(ops, line)
    if len(route) < 2 or len(stops) < 2 or not speed:
        return 0.0
    try:
        return float(ridership_matrix.estimate_planned_route_riders(
            ops, route, int(ops.get_year()), speed_mph=speed, pace=line.running_pace(), vehicles=round(float(vehicles), 2),
            fare=float(ops.get_line_fare(line) or 0), exclude_lines=(line.name,), stops=stops))
    except Exception:
        return 0.0


def _ai_best_service_growth(ops, player, line_name: str, line,
                            most: int = AI_SERVICE_GROWTH_MAX_NEW_VEHICLES) -> Optional[int]:
    """How many more vehicles the line should get, every one of its vehicles then running as often as
    it can at the peak: 0 (only run its own more often) up to ``most``,
    whichever adds the most profit a year (see AI_SERVICE_TRIAL_*). None when more service would not
    pay, or cannot be paid for. Last year's peak riders are scaled by how many more the ridership
    model expects than with the service that ran."""
    from game_presets import CAPACITY_PERIOD, HOURS_PER_YEAR, SCHEDULE_PERIOD_YEAR_FRACTIONS
    vehicles = list(getattr(line, 'vehicles', None) or [])
    n = len(vehicles)
    if n <= 0 or not hasattr(line, 'busy_vehicles'):
        return None
    try:
        history = ops._year_end_history()
        last = history.get(max(history)) if history else None
    except Exception:
        last = None
    riders = float(((last or {}).get('ridership') or {}).get(line_name, 0) or 0)
    if riders <= 0:
        return None   # (no riders seen yet: nothing to scale the model by)
    # A line not running right now (its timetable empty, e.g. while its vehicles change during the
    # turn) has no running cost to compare with, and last year's riders came from another fleet:
    # decide once it runs again.
    busy = float(line.busy_vehicles(CAPACITY_PERIOD))
    if busy <= 0 or float(ops.get_line_operating_cost(line) or 0) <= 0:
        return None
    # Only the peak's service grows: only its riders do.
    by_period = (getattr(ops, 'last_line_period_riders', None) or {}).get(line_name) or {}
    counted = sum(float(v or 0) for v in by_period.values())
    if counted > 0:
        riders *= float(by_period.get(CAPACITY_PERIOD, 0) or 0) / counted
    now = _ai_line_riders_with_vehicles(ops, line, busy)
    if now <= 0 or riders <= 0:
        return None
    year = int(ops.get_year())
    hours = SCHEDULE_PERIOD_YEAR_FRACTIONS.get(CAPACITY_PERIOD, 0) * HOURS_PER_YEAR
    per_vehicle_run = hours * float(ops.get_schedule_operating_cost_per_train_hour(year, line) or 0)
    # (what is left of the fares after income tax)
    fare = float(ops.get_line_fare(line) or 0) * ops.fare_keep_share(player, against_costs=True)
    full = max(busy, float(line.busy_vehicles(CAPACITY_PERIOD, line.get_max_frequency_per_hour(CAPACITY_PERIOD))))
    full_share = full / n   # (of its vehicles, how much the fullest timetable keeps running)
    seats = float((ops.get_line_capacity_by_period(line) or {}).get(CAPACITY_PERIOD, 0) or 0)
    sample = vehicles[0]
    upkeep = _ai_vehicle_upkeep(sample)
    upkeep += ops.train_line_upkeep(sample, line=line) + _ai_train_rent(ops, line)
    price = 0.0
    try:
        offers = _ai_vehicle_offers(ops, player, line, _ai_line_vehicle_class(line_name, line))
        if offers:
            price = float(ops.get_effective_marketplace_price_for_player(player, offers[0].get_price(year)))
    except Exception:
        price = 0.0
    engineer = _ai_engineer_annual_cost(ops, year, player)
    spare_engineers = max(0, _ai_spare_engineers(ops, player))
    money, reserve = float(ops.get_player_money(player)), _ai_growth_cash_reserve(ops, player)
    top = float(line.get_max_frequency_per_hour(CAPACITY_PERIOD) or 0)
    best, best_gain = None, 0.0
    for added in range(0, most + 1):
        if added and top * (n + added - 1) / n >= AI_SERVICE_GROWTH_TARGET_PEAK:
            break   # (often enough without this one)
        running = (n + added) * full_share
        if running <= busy * 1.02:
            continue
        extra_run = (running - busy) * per_vehicle_run
        new_engineers = max(0, added - spare_engineers)
        if added:
            # Only with money to spare after buying.
            if money - added * price - extra_run - new_engineers * engineer < reserve:
                break
        elif money < 2.0 * extra_run:
            continue   # (nothing to buy: its fares come in as the trains run)
        growth = min(AI_SERVICE_MAX_RIDER_GROWTH, _ai_line_riders_with_vehicles(ops, line, running) / now)
        expected = riders * growth
        if seats > 0:   # (no more riders than seats)
            expected = min(expected, max(riders, seats * running / busy))
        extra_fares = (expected - riders) * fare
        extra_cost = extra_run + added * (upkeep + price / AI_SERVICE_TRIAL_PAYBACK_YEARS) + new_engineers * engineer
        gain = extra_fares - extra_cost
        if extra_fares > AI_SERVICE_TRIAL_MARGIN * extra_cost and gain > best_gain:
            best, best_gain = added, gain
    return best


def _ai_grow_paying_lines(ops, player, game_map) -> list:
    """Lines whose riders would pay for more service get it (_ai_best_service_growth): their own
    vehicles run as often as they can at the peak, and more vehicles are added where those pay too
    (best-paying lines first, keeping _ai_growth_cash_reserve). Returns a summary per line."""
    from game_presets import CAPACITY_PERIOD
    if not game_map:
        return []
    map_lines = game_map.get_lines_by_name() or {}
    candidates = []
    for ln in player.get_line_names() or []:
        line = map_lines.get(ln)
        if line is None or not getattr(line, 'vehicles', None) or not hasattr(line, 'get_max_frequency_per_hour'):
            continue
        if ops.is_line_damaged(line) if hasattr(ops, 'is_line_damaged') else False:
            continue
        top = float(line.get_max_frequency_per_hour(CAPACITY_PERIOD) or 0)
        if top <= 0:
            continue
        # (a company that must watch its money tries one more vehicle at a time)
        wanted = _ai_best_service_growth(ops, player, ln, line, most=1 if (
            _ai_early_years(ops, player) or float(getattr(player, 'last_year_net', 0) or 0) <= 0)
            else AI_SERVICE_GROWTH_MAX_NEW_VEHICLES)
        if wanted is None:
            continue
        candidates.append((-_ai_line_service_return(ops, ln, line), ln, line, wanted))
    summary = []
    # Growth spends only money the company can spare.
    reserve = int(_ai_growth_cash_reserve(ops, player))
    for _r, ln, line, wanted in sorted(candidates, key=lambda c: (c[0], c[1])):
        if _ai_turn_time_low(ops, 10.0):
            break
        added = 0
        for _ in range(wanted):
            if int(ops.get_player_money(player)) - _ai_cheapest_vehicle_price(ops, player, ln, line) <= reserve:
                break
            if not _ai_add_vehicle_to_full_line(ops, player, game_map, ln, line, reserve, worth_it=True):
                break
            added += 1
        # (nothing bought: its own vehicles run in full only where that alone pays)
        if added or wanted == 0 or _ai_best_service_growth(ops, player, ln, line, most=0) is not None:
            _ai_set_schedule(ops, line, CAPACITY_PERIOD, AI_SCHEDULE_MAX)
            line._ai_service_trial_year = int(ops.get_year())
        if added:
            summary.append({'line': ln, 'vehicles': added, 'return': round(-_r, 1),
                            'peak': float(line.get_max_frequency_per_hour(CAPACITY_PERIOD) or 0)})
    return summary


def _ai_move_vehicle(ops, player, vehicle, line_name: str) -> bool:
    """Take a vehicle off its line and put it on another of the company's."""
    from vehicle import Trainset
    kind, arg = ('trainset', 'trainset') if isinstance(vehicle, Trainset) else ('vehicle', 'vehicle')
    try:
        ops.submit_move(player, f'unassign_{kind}', **{arg: vehicle})
        ops.submit_move(player, f'assign_{kind}', **{arg: vehicle}, line_name=line_name)
        return True
    except Exception:
        return False


def _ai_express_stops(ops, line, every: int) -> list:
    """The stations an express version of the line would serve: both ends and, between them, the
    one with the most people near it of each ``every`` in a row."""
    stations = ops.line_stations_in_order(line)
    population = ops.get_map().population or {}

    def people(st):
        x, y = int(round(st.get_x())), int(round(st.get_y()))
        return sum(float(population.get((x + dx, y + dy), 0) or 0) for dx in (-1, 0, 1) for dy in (-1, 0, 1))
    inner = stations[1:-1]
    blocks = [inner[i:i + every] for i in range(0, len(inner), every)]
    picks = [max(block, key=people) for block in blocks if len(block) == every or len(blocks) == 1]
    return [stations[0], *picks, stations[-1]]


def _ai_try_express_line(ops, player, game_map) -> Optional[dict]:
    """Duplicate one of the company's paying lines as an express, when the fares it adds to the
    company's should beat its costs (game_presets.AI_EXPRESS_*). Returns the move's result."""
    from game_presets import (AI_EXPRESS_CHECK_YEARS, AI_EXPRESS_MARGIN, AI_EXPRESS_MIN_STATIONS, AI_EXPRESS_MOVED_SHARES,
                              AI_EXPRESS_STOP_EVERY, AI_EXPRESS_VEHICLES, AI_PLANNED_MAINTENANCE_WORKERS,
                              maintenance_quality_gain)
    import ridership_matrix
    from line_duplicates import track_group
    from operations import vehicle_speed_source
    if float(getattr(player, 'last_year_net', 0) or 0) <= 0 or _ai_idle_finished_lines(ops, player):
        return None
    year = int(ops.get_year())
    lines = game_map.get_lines_by_name() or {}
    history = ops._year_end_history()
    earned = ((history.get(max(history)) or {}).get('profit') or {}) if history else {}
    own = [n for n in player.get_line_names() or [] if n in lines]
    money, reserve = float(ops.get_player_money(player)), _ai_growth_cash_reserve(ops, player)
    for name in sorted(own, key=lambda n: -float(earned.get(n, 0) or 0)):
        line = lines[name]
        if _ai_turn_time_low(ops, 10.0):
            return None
        if (_line_is_ferry(line) or track_group(line) is not None or float(earned.get(name, 0) or 0) <= 0
                or len(line.get_stations() or []) < AI_EXPRESS_MIN_STATIONS or not getattr(line, 'vehicles', None)
                or year - int(getattr(line, '_ai_express_checked', -99)) < AI_EXPRESS_CHECK_YEARS
                or ops.is_line_damaged(line) or ops.get_game().line_still_being_built(name)):
            continue
        line._ai_express_checked = year
        # (its fastest vehicles would go to the express)
        fastest = sorted(line.vehicles, key=lambda v: -float(
            getattr(vehicle_speed_source(v), 'average_speed', 0) or 0))
        speeds = [float(getattr(vehicle_speed_source(v), 'average_speed', 0) or 0) for v in fastest]
        if hasattr(line, 'traffic'):
            from game_presets import average_by_trips
            slow = average_by_trips({p: line.traffic(p) for p in ('peak', 'off_peak', 'night')}, year)
            speeds = [speed / slow for speed in speeds]
        price = _ai_cheapest_vehicle_price(ops, player, name, line)
        if min(speeds) <= 0 or price <= 0 or len(ops.line_stations_in_order(line)) < AI_EXPRESS_MIN_STATIONS:
            continue
        stations = _ai_express_stops(ops, line, AI_EXPRESS_STOP_EVERY)
        if len(stations) >= len(line.get_stations()):
            continue
        is_bus, fare = _line_is_bus(line), float(ops.get_line_fare(line) or 0)
        length = len(stations) - 1   # (its costs: its stops, a mile's track each to be careful, though it shares track)
        best = None
        own_fleet = len(line.vehicles)
        moves = sorted({round(own_fleet * share) for share in AI_EXPRESS_MOVED_SHARES} - {0, own_fleet})
        for fleet, moved in [(n, False) for n in AI_EXPRESS_VEHICLES] + [(n, True) for n in moves]:
            costs = (ops.estimate_planned_line_yearly_costs(length, year, player, is_bus=is_bus, vehicles=0 if moved else fleet)
                     + (0 if moved else fleet) * (price / AI_SERVICE_TRIAL_PAYBACK_YEARS
                                                  + ops.train_track_rent(line, year)))
            if money < (costs if moved else fleet * price + costs + reserve):
                continue   # (its own vehicles cost it nothing; new ones leave a year of its costs in hand)
            riders, lost = ridership_matrix.estimate_duplicate_line_riders(
                ops, line, [(float(st.get_x()), float(st.get_y())) for st in stations], year, set(own),
                kept_service=1.0 - fleet / own_fleet if moved else 1.0,
                speed_mph=sum(speeds[:fleet]) / len(speeds[:fleet]), vehicles=fleet, fare=fare,
                quality=float(line.base_quality) + maintenance_quality_gain(AI_PLANNED_MAINTENANCE_WORKERS))
            gain = (riders - lost) * fare * ops.fare_keep_share(player, against_costs=True)
            if best is None or gain - costs * AI_EXPRESS_MARGIN > best[0]:
                best = (gain - costs * AI_EXPRESS_MARGIN, fleet, moved, gain, costs)
        if best is None or best[0] <= 0:
            continue
        _margin, fleet, moved, gain, costs = best
        new_name = f"{name} Express"
        if ops.is_line_name_in_use(new_name):
            continue
        result = ops.submit_move(player, 'duplicate_line', line_name=name, new_name=new_name, stations=stations)
        # Its vehicles: the number it was judged with, run as often as they allow in the periods the
        # original runs (as much of the time as it does).
        busy = {p: min(1.0, float(line.schedule.get(p, 0) or 0) / max(0.01, float(line.get_max_frequency_per_hour(p) or 0)))
                for p in ('peak', 'off_peak', 'night')}
        for vehicle in fastest[:fleet] if moved else ():
            _ai_move_vehicle(ops, player, vehicle, new_name)
        _ai_serve_every_line(ops, player)
        express = lines[new_name]
        while not moved and 0 < len(express.vehicles) < fleet:
            if not _ai_add_vehicle_to_full_line(
                    ops, player, game_map, new_name, express, int(reserve), worth_it=True):
                break
        if express.vehicles:
            for period, share in busy.items():
                for ln in (express, line) if moved else (express,):
                    _ai_set_schedule(ops, ln, period, share * float(ln.get_max_frequency_per_hour(period) or 0))
        return {**result, 'fares': int(gain), 'costs': int(costs), 'vehicles': len(express.vehicles), 'moved': moved}
    return None


# Rescuing a losing line before it is sold (see _ai_rescue_losing_lines).
AI_LINE_RESCUE_YEARS = 2            # years of rescue measures before a still-losing line is sold
# A new line's riders take years to come: for its first AI_LINE_BUILDUP_YEARS years one whose fares
# already pay AI_LINE_BUILDUP_SHARE of its costs keeps its whole timetable and is not sold, while
# the company's money covers AI_LINE_BUILDUP_CASH_YEARS years of its loss.
AI_LINE_BUILDUP_YEARS = 5
AI_LINE_BUILDUP_SHARE = 0.4
AI_LINE_BUILDUP_CASH_YEARS = 3
AI_FARE_SHARES = (1.0, 0.85, 0.7, 0.55, 0.4)   # fares tried, as shares of the most riders accept
AI_FARE_MIN_GAIN = 1.02             # a lower fare must bring in at least 2% more than a higher one
AI_RESCUE_CUT_RETRY_YEARS = 5       # a cut off-peak or night timetable is tried again after this


def _ai_line_year_result(ops, line_name: str, line):
    """(last year's fares after income tax, a year's costs now) for a line that ran all of last year, else None.
    Costs: running the timetable plus the line's upkeep (track or stops, and its vehicles)."""
    try:
        history = ops._year_end_history()
    except Exception:
        return None
    if not history:
        return None
    last_year = max(history)
    last, before = history.get(last_year) or {}, history.get(last_year - 1) or {}
    if line_name not in (last.get('profit') or {}) or line_name not in (before.get('profit') or {}):
        return None   # (not running all of last year: too early to judge)
    y = int(ops.get_year())
    revenue = float((last.get('profit') or {}).get(line_name, 0) or 0)
    revenue *= ops.fare_keep_share(getattr(line, 'owner', None), y, against_costs=True)
    try:
        cost = float(ops.get_line_operating_cost(line) or 0) + float(ops.calc_line_maintenance(line, y) or 0)
    except Exception:
        return None
    return revenue, cost


def _ai_best_fare(ops, line) -> Optional[float]:
    """The fare (in the year's fare steps) that should bring in the most: the highest the line's riders
    accept this year (its length, speed and quality raise it: Operations.get_line_max_acceptable_fare),
    or a lower one where the ridership model expects the extra riders to pay more in all, or where too many
    ride its slower vehicles, on which they accept less (Operations.line_fare_acceptance)."""
    import ridership_matrix
    from inflation_utils import fare_step
    y = int(ops.get_year())
    step = fare_step(y)
    try:
        low, cap = (float(x) for x in ops.get_line_fare_range(line, y))
    except Exception:
        return None
    if cap <= 0:
        return None
    def to_step(dollars):   # (up: riders who accept 2.4 cents pay that on a line that asks 2.5)
        return round(math.ceil(dollars / step - 1e-6) * step, 3)
    def paid(fare):   # (a would-be rider, on average: some on the slower vehicles leave)
        return ops.line_fare_acceptance(line, fare, y)[1]
    # (above the fare that takes in the most from the same riders there is nothing to gain)
    top = cap = max((max(step, to_step(low + (cap - low) * k / 8)) for k in range(9 if cap > low else 1)),
                    key=paid)
    route = [tuple(p[:2]) for p in (line.get_route() or [])]
    stops = [(float(st.get_x()), float(st.get_y())) for st in (line.get_stations() or [])]
    speed = _ai_line_speed(ops, line)
    if len(route) < 2 or len(stops) < 2 or not speed:
        return top
    # The answer is kept for the year while the line itself stays as it is (the fares are looked
    # at again after every change to any line).
    known = ops.__dict__.setdefault('_ai_best_fares', {})
    setting = (y, low, cap, tuple(route), tuple(stops), round(speed, 3), line.running_pace(), len(line.vehicles))
    if (known.get(line.name) or (None,))[0] == setting:
        return known[line.name][1]

    def revenue(fare):
        return paid(fare) * float(ridership_matrix.estimate_planned_route_riders(
            ops, route, y, speed_mph=speed, pace=line.running_pace(), vehicles=len(line.vehicles),
            fare=fare, exclude_lines=(line.name,), stops=stops))

    # (nobody rides at a fare who would not ride at the lowest one: a fare that could not win even with all
    # the lowest one's riders is not looked into)
    lowest = min((f for f in (to_step(cap * share) for share in AI_FARE_SHARES) if f > 0), default=None)
    most_riders = None
    best, best_revenue = top, None
    for share in AI_FARE_SHARES:
        fare = to_step(cap * share)
        if fare <= 0 or (best_revenue is not None and fare >= best):
            continue
        if best_revenue is not None and fare > lowest:
            if most_riders is None:
                try:
                    most_riders = revenue(lowest) / max(1e-9, paid(lowest))
                except Exception:
                    break
            if fare * most_riders * (1.0 + 1e-9) <= best_revenue * AI_FARE_MIN_GAIN:
                continue
        if best_revenue is not None and _ai_turn_time_low(ops, 5.0):
            break
        try:
            earned = revenue(fare)
        except Exception:
            break
        if best_revenue is None or earned > best_revenue * AI_FARE_MIN_GAIN:
            best, best_revenue = fare, earned
    else:
        known[line.name] = (setting, best)   # (every fare was tried)
    return best


def _ai_rescue_cut_timetable(ops, line, line_name: str) -> list:
    """Off-peak and night timetables whose riders paid less than running them cost are cut to
    nothing (the peak keeps running). Returns the periods cut."""
    from game_presets import SCHEDULE_PERIOD_YEAR_FRACTIONS, HOURS_PER_YEAR, CAPACITY_PERIOD
    period_riders = (getattr(ops, 'last_line_period_riders', None) or {}).get(line_name) or {}
    if not hasattr(line, 'busy_vehicles'):
        return []
    y = int(ops.get_year())
    price = float(ops.get_schedule_operating_cost_per_train_hour(y, line) or 0)
    fare = float(ops.get_line_fare(line) or 0)
    try:
        fare = float(ops.line_fare_paid(line, y))
    except Exception:
        pass
    cut = []
    cuts = dict(getattr(line, '_ai_rescue_cut_periods', None) or {})
    for p in ('off_peak', 'night'):
        if p == CAPACITY_PERIOD:
            continue
        current = float((getattr(line, 'schedule', None) or {}).get(p, 0) or 0)
        hours = SCHEDULE_PERIOD_YEAR_FRACTIONS.get(p, 0) * HOURS_PER_YEAR
        if current <= 0 or hours <= 0 or price <= 0:
            continue
        revenue = float(period_riders.get(p, 0) or 0) * fare
        if revenue < line.busy_vehicles(p, current) * hours * price:
            ops.submit_move(ops.get_line_owner(line), 'set_schedule', line=line, schedule={p: 0.0})
            cuts[p] = y
            cut.append(p)
    if cuts:
        line._ai_rescue_cut_periods = cuts
    return cut


def _ai_rescue_spare_vehicles(ops, player, line_name: str, line) -> int:
    """Sell the line's vehicles its timetable never keeps busy (it keeps at least one).
    Returns how many were sold."""
    if not hasattr(line, 'busy_vehicles'):
        return 0
    n = len(getattr(line, 'vehicles', None) or [])
    needed = max(1, math.ceil(max(line.busy_vehicles(p) for p in ('peak', 'off_peak', 'night')) - 1e-6))
    sold = 0
    for ts in list(player.get_trainsets() or []):
        if n - sold <= needed:
            break
        if not hasattr(ts, 'get_line_assignment') or ts.get_line_assignment() != line_name:
            continue
        try:
            r = ops.submit_move(player, 'sell_trainset', trainset=ts)
        except Exception:
            continue
        if r and r.get('sale_price', 0):
            sold += 1
    # (a bus or ferry line's own vehicles, too)
    from vehicle import Trainset
    for v in list(getattr(line, 'vehicles', None) or []):
        if n - sold <= needed:
            break
        if isinstance(v, Trainset):
            continue
        try:
            ops.submit_move(player, 'sell_vehicle', vehicle=v)
        except Exception:
            continue
        sold += 1
    return sold


def ai_line_cut_periods(line, year: int) -> set:
    """Periods a rescue cut (see _ai_rescue_cut_timetable) that stay cut in ``year``."""
    cuts = getattr(line, '_ai_rescue_cut_periods', None) or {}
    return {p for p, y in cuts.items() if int(year) - int(y) < AI_RESCUE_CUT_RETRY_YEARS}


def _ai_rescue_losing_lines(ops, player, game_map) -> list:
    """Lines whose fares last year did not cover a year's costs are rescued before any sale:
    the fare that brings in the most (ridership model), off-peak and night service cut where
    its riders do not pay for it, and vehicles the timetable no longer needs sold. A line still
    losing money after AI_LINE_RESCUE_YEARS years of this is sold for scrap (half its building
    cost back), one a turn, the company's last line only when it is hopeless (AI_HOPELESS_LINE_SHARE). Returns a summary per line."""
    if not game_map:
        return []
    from game_presets import AI_HOPELESS_LINE_MIN_CASH, AI_HOPELESS_LINE_SHARE
    map_lines = game_map.get_lines_by_name() or {}
    y = int(ops.get_year())
    summary = []
    sold_one = False
    for ln in sorted(player.get_line_names() or []):
        line = map_lines.get(ln)
        if line is None or not getattr(line, 'vehicles', None) or len(line.get_stations() or []) < 2:
            continue
        if ops.is_line_damaged(line) if hasattr(ops, 'is_line_damaged') else False:
            continue
        result = _ai_line_year_result(ops, ln, line)
        if result is None:
            continue
        revenue, cost = result
        first = getattr(line, '_ai_first_result_year', None)
        if first is None:
            first = line._ai_first_result_year = y
        if revenue >= cost:
            if getattr(line, '_ai_rescue_since', None) is not None:
                line._ai_rescue_since = None
            continue
        since = getattr(line, '_ai_rescue_since', None)
        if since is None:
            since = line._ai_rescue_since = y
        entry = {'line': ln, 'fares': int(revenue), 'costs': int(cost), 'since': int(since)}
        building_up = (y - int(first) < AI_LINE_BUILDUP_YEARS and revenue >= cost * AI_LINE_BUILDUP_SHARE
                       and int(ops.get_player_money(player)) >= (cost - revenue) * AI_LINE_BUILDUP_CASH_YEARS)
        # (the company's last line only when it is hopeless and there is money for another start)
        hopeless = (revenue < cost * AI_HOPELESS_LINE_SHARE and int(ops.get_player_money(player))
                    >= ops.inflate_economic_value(AI_HOPELESS_LINE_MIN_CASH, max_factor=10.0))
        if (not building_up and y - int(since) >= AI_LINE_RESCUE_YEARS and not sold_one
                and (len(player.get_line_names() or []) > 1 or hopeless) and hasattr(ops, 'sell_line_complete')):
            try:
                r = ops.submit_move(player, 'sell_line', line_name=ln)
                entry['sold'] = int((r or {}).get('refund', 0) or 0)
                sold_one = True
                summary.append(entry)
                continue
            except Exception:
                pass
        if _ai_turn_time_low(ops, 10.0):
            summary.append(entry)
            continue
        fare = _ai_best_fare(ops, line)
        if fare is not None and fare != float(ops.get_line_fare(line) or 0):
            ops.submit_move(player, 'set_fare', line=line, fare=fare)
            entry['fare'] = fare
        cut = [] if building_up else _ai_rescue_cut_timetable(ops, line, ln)
        if cut:
            entry['cut'] = cut
        sold = _ai_rescue_spare_vehicles(ops, player, ln, line)
        if sold:
            entry['vehicles_sold'] = sold
        summary.append(entry)
    return summary


def _ai_in_service_sale_order(player, game_map) -> list:
    """Vehicles the company could sell off its lines (never a line's last one), those on lines
    being rescued (see _ai_rescue_losing_lines) first, longest-losing first. Not off a line whose
    fares pay for running its vehicles: with fewer of them it would lose more riders than costs."""
    lines = game_map.get_lines_by_name() if game_map is not None else {}
    earning = {entry.get('name') for entry in (getattr(player, 'last_earnings_report', None) or {}).get('lines') or []
               if float(entry.get('fares') or 0) > float(entry.get('running') or 0)}
    out = []
    for ts in (player.get_trainsets() or []):
        name = ts.get_line_assignment() if hasattr(ts, 'get_line_assignment') else None
        line = lines.get(name) if name else None
        if line is None or name in earning or len(getattr(line, 'vehicles', None) or []) <= 1:
            continue
        since = getattr(line, '_ai_rescue_since', None)
        out.append(((0, int(since)) if since is not None else (1, 0), ts))
    return [ts for _k, ts in sorted(out, key=lambda e: e[0])]


def _ai_try_assign_first_trainset_to_line(ops, player, game_map, line_name: str) -> Optional[dict]:
    """Assign an unassigned trainset to a line that has two built stations and no vehicles."""
    return _ai_try_assign_trainset_to_line(
        ops, player, game_map, line_name, require_empty_line=True,
    )


AI_INFILL_MAX_PER_TURN = 2
AI_INFILL_NEAR_LINE_M = 60.0       # a stop this close to another line serves its riders
AI_INFILL_TRANSFER_MERGE_M = 20.0  # joins an own station this close (same as station merging)
AI_INFILL_SAMPLE_GRID = 0.05       # route sampling step (grid units)
AI_INFILL_RESERVE_STATIONS = 3     # keep cash for this many stations after building one


def _ai_route_samples(route: list, step: float) -> list:
    """Points every ``step`` grid units along a polyline (vertices included)."""
    pts = [(float(p[0]), float(p[1])) for p in route or []]
    out = []
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        seg = math.hypot(x2 - x1, y2 - y1)
        n = max(1, int(seg // step))
        for k in range(n):
            t = k / n
            out.append((x1 + (x2 - x1) * t, y1 + (y2 - y1) * t))
    if pts:
        out.append(pts[-1])
    return out


def _ai_samples_in_end_clusters(route: list, samples: list, share: float) -> list:
    """Samples within ``share`` of the route length from either end (along the route)."""
    pts = [(float(p[0]), float(p[1])) for p in route or []]
    if len(pts) < 2:
        return list(samples)
    cum = [0.0]
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        cum.append(cum[-1] + math.hypot(x2 - x1, y2 - y1))
    total = cum[-1]
    if total <= 0:
        return list(samples)

    def along(px, py):
        best = (float('inf'), 0.0)
        for k, ((x1, y1), (x2, y2)) in enumerate(zip(pts, pts[1:])):
            dx, dy = x2 - x1, y2 - y1
            den = dx * dx + dy * dy
            t = 0.0 if den <= 0 else max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / den))
            d = math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))
            if d < best[0]:
                best = (d, cum[k] + t * math.sqrt(den))
        return best[1]

    edge = total * share
    return [(px, py) for px, py in samples if along(px, py) <= edge or along(px, py) >= total - edge]


def _ai_infill_station_for_line(ops, player, game_map, line_name: str, line, mx: float, my: float):
    """Best retroactive stop for one line: ('merge', station) or ('new', (x, y), score) or None."""
    route = list(ops.get_line_route_including_extensions(line_name) or [])
    if len(route) < 2:
        return None
    samples = _ai_route_samples(route, AI_INFILL_SAMPLE_GRID)
    if _ai_line_service_type(line_name, line) == "commuter_bus":
        # Commuter/express buses: stops bunch up at each end, none on the run between.
        from ai_specialties import COMMUTER_BUS_CLUSTER_SHARE
        samples = _ai_samples_in_end_clusters(route, samples, COMMUTER_BUS_CLUSTER_SHARE)
    if not samples:
        return None

    def _dist_m(ax, ay, bx, by):
        return math.hypot((bx - ax) * mx, (by - ay) * my)

    own_lines = set(player.get_line_names())
    stations = list(getattr(game_map, 'stations', None) or [])
    # 1. Transfer: join one of this player's stations on another of its lines.
    for st in stations:
        served = set(getattr(st, 'line_names', None) or [])
        if line_name in served or not (served & (own_lines - {line_name})):
            continue
        sx, sy = float(st.get_x()), float(st.get_y())
        if min(_dist_m(px, py, sx, sy) for px, py in samples) <= AI_INFILL_TRANSFER_MERGE_M:
            return ('merge', st)

    spacing = _get_ai_station_spacing(line_name=line_name, line=line)
    existing = _get_all_station_coords(game_map, ops)
    other_segments = []
    for other_name, other in (game_map.get_lines_by_name() or {}).items():
        if other_name == line_name:
            continue
        o_route = [(float(p[0]), float(p[1])) for p in (other.get_route() or [])]
        other_segments.extend(zip(o_route, o_route[1:]))

    def _near_other_line(px, py) -> bool:
        lim = AI_INFILL_NEAR_LINE_M
        for (ax, ay), (bx, by) in other_segments:
            if (min(ax, bx) * mx - lim > px * mx or max(ax, bx) * mx + lim < px * mx
                    or min(ay, by) * my - lim > py * my or max(ay, by) * my + lim < py * my):
                continue
            dx, dy = (bx - ax) * mx, (by - ay) * my
            den = dx * dx + dy * dy
            qx, qy = (px - ax) * mx, (py - ay) * my
            t = 0.0 if den <= 0 else max(0.0, min(1.0, (qx * dx + qy * dy) / den))
            if math.hypot(qx - t * dx, qy - t * dy) <= lim:
                return True
        return False

    game = ops.get_game() if hasattr(ops, 'get_game') else None
    min_pop = int(getattr(game, 'ai_min_population', 100) or 100) if game is not None else 100
    best = None
    for px, py in samples:
        if any(math.hypot(px - sx, py - sy) < spacing for sx, sy in existing):
            continue
        pop = _ai_population_near_point(game_map, px, py)
        if pop <= 0:
            continue
        # 2. Next to another line: riders can walk between the lines here.
        # 3. Otherwise a population centre along the route.
        if _near_other_line(px, py):
            score = 1_000_000 + pop
        elif pop >= min_pop:
            score = pop
        else:
            continue
        if best is None or score > best[2]:
            best = ('new', (px, py), score)
    return best


def ai_add_infill_stations(ops, player, max_new: int = AI_INFILL_MAX_PER_TURN) -> list:
    """Retroactively add stops to an AI's built lines: transfers, next to other lines, and
    population centres along the route. Returns add_station result dicts."""
    if ops is None or player is None or not getattr(player, 'is_ai', False):
        return []
    game_map = ops.get_map()
    if game_map is None:
        return []
    try:
        from ai_street_router import grid_metric_scale
        mx, my = grid_metric_scale(game_map)
    except Exception:
        mx = my = 1000.0
    map_lines = game_map.get_lines_by_name() or {}
    station_cost = _ai_station_cost_each(ops)
    current_year = ops.get_year()
    added = []
    for ln in list(player.get_line_names()):
        if len(added) >= max_new:
            break
        line = map_lines.get(ln)
        if line is None or _line_is_ferry(line) or getattr(line, 'duplicate_of', None):
            continue   # (an express keeps to its few stops)
        if ops.get_player_money(player) < station_cost * (1 + AI_INFILL_RESERVE_STATIONS):
            break
        pick = _ai_infill_station_for_line(ops, player, game_map, ln, line, mx, my)
        if pick is None:
            continue
        if pick[0] == 'merge':
            st = pick[1]
            try:
                r = ops.add_station_to_line_at_point(player, ln, st.name, st.get_x(), st.get_y())
            except (ValueError, TypeError):
                r = None
            if r and r.get('success'):
                added.append({**r, 'line_name': ln, 'station_name': st.name, 'point': (st.get_x(), st.get_y())})
            continue
        x, y = pick[1]
        if not _ai_station_point_not_in_water(game_map, x, y) or not _ai_station_site_ok(ops, player, x, y):
            continue
        name = _ai_resolve_unique_station_name(
            ops, player, _generate_ai_station_name(ops, game_map, x, y, current_year, line_name=ln),
            x=float(x), y=float(y), line_name=ln,
        )
        try:
            # Paid, queued construction (same path as stations opened with a new line).
            r = _ai_submit_build(ops, player, 'create_station', station_name=name, x=x, y=y, line_names=[ln])
        except (ValueError, TypeError):
            r = None
        if _ai_station_create_ok(r):
            added.append({**(r if isinstance(r, dict) else {}), 'line_name': ln, 'station_name': name, 'point': (x, y)})
    return added


# Minimal service (trains/hour) used when the profit-based schedule comes out as zero: a line
# with two open stations always runs, so it can build ridership.
AI_MIN_SERVICE_SCHEDULE = {'peak': 1.0, 'off_peak': 0.5, 'night': 0.0}


# During an AI turn its schedule changes are only planned (ops._ai_schedule_plan); each line's
# schedule is then changed at most once, at the very end of the turn (_ai_apply_schedule_plan).
AI_SCHEDULE_MAX = 'max'   # planned value: the most trains/hour the line can run then


def _ai_rehire_after_war(ops, player) -> list:
    """After a war, hire back the workers the draft took, as many of each kind as the company
    can afford (ordinary hiring moves). Returns [{'worker', 'count'}] hired."""
    from worker import CONSTRUCTION_WORKER, ENGINEER, LAWYER, MAINTENANCE_WORKER
    wanted = dict(getattr(player, 'war_workers_to_rehire', None) or {})
    if not wanted:
        return []
    player.war_workers_to_rehire = {}
    types = {w.name: w for w in (ENGINEER, CONSTRUCTION_WORKER, MAINTENANCE_WORKER, LAWYER)}
    hired = []
    for name, count in wanted.items():
        worker_type = types.get(name)
        if worker_type in (CONSTRUCTION_WORKER, MAINTENANCE_WORKER):
            count = min(int(count), _ai_workers_to_hire(ops, player, worker_type))
        for qty in range(int(count), 0, -1):
            if worker_type is None:
                break
            try:
                ops.submit_move(player, 'rent_workers', worker_type=worker_type, quantity=qty)
            except Exception:
                continue   # (too dear, too few for hire or a strike: try fewer)
            hired.append({'worker': name, 'count': qty})
            break
    return hired


def _ai_idle_finished_lines(ops, player) -> list:
    """The company's finished lines (ready to earn, two built stations) that run no vehicle. A line
    with sections still being built is not finished: it takes no vehicles yet (_ai_assign_move)."""
    lines = ops.get_map().get_lines_by_name() or {}
    idle = []
    for name in player.get_line_names() or []:
        line = lines.get(name)
        if line is None or getattr(line, 'vehicles', None) or ops.get_game().line_still_being_built(name):
            continue
        if (_line_complete_station_count(line) >= 2 and ops.line_is_ready_to_earn(line, player)
                and not ops.line_trains_in_workshop(line)):
            idle.append(name)
    return idle


def _ai_idle_lines_block_new_lines(ops, player) -> list:
    """Idle lines that stop the company building a new line: a company does not open new lines
    while finished ones sit with no vehicles. Once a year it first tries to put vehicles on them
    (_ai_serve_every_line), so a line finished at the year end does not hold up the next turn."""
    try:
        idle = _ai_idle_finished_lines(ops, player)
        year = int(ops.get_year())
        if idle and getattr(player, '_ai_idle_serve_year', None) != year:
            player._ai_idle_serve_year = year
            _ai_serve_every_line(ops, player)
            idle = _ai_idle_finished_lines(ops, player)
        return idle
    except Exception:
        return []


def _ai_track_levels(ops, player, kind: str, args: dict) -> list:
    """The elevation levels of a planned build ('create_line' or 'extend_line' with its arguments):
    for train lines, ground level instead of street level wherever that is cheaper
    (Operations.cheapest_track_levels)."""
    from game_presets import AI_COMMUTER_GROUND_COST_SHARE
    levels = args['elevation_levels']
    try:
        if kind == 'create_line':
            commuter = bool(args.get('commuter_rail'))
            if args.get('is_bus_line') or args.get('is_ferry_line'):
                return levels
            points = list(args['points'])
        else:
            line = (ops.get_map().get_lines_by_name() or {}).get(args['line_name'])
            if line is None or _line_is_bus(line) or _line_is_ferry(line):
                return levels
            route = ops.get_line_route_including_extensions(args['line_name'])
            points = [route[-1 if args['extend_from_end'] else 0]] + list(args['additional_points'])
            commuter = _ai_line_service_type(args['line_name'], line) == 'commuter'
        if len(levels) != len(points) - 1:
            return levels
        return ops.cheapest_track_levels(
            points, levels, player, ground_share=AI_COMMUTER_GROUND_COST_SHARE if commuter else 1.0)
    except ValueError:
        return levels   # (the route breaks a building rule: the build itself says which)


def _ai_levels_off_the_street(ops, player, kind: str, args: dict) -> list:
    """The levels of a planned train line or extension (``args`` with the cheapest ones) with as much of it off the
    street as the company can well pay for: trains are slower there. Horsecar, trolley and LRV lines
    stay as they are, and so does a line built with a loan."""
    from game_presets import (
        AI_COMMUTER_GROUND_COST_SHARE, AI_OFF_STREET_LOSS_YEARS_HELD, AI_OFF_STREET_SPARE_MONEY_SHARE, AI_STREET_SHUN_FACTORS,
        track_level_cost_factor,
    )
    levels = args['elevation_levels']
    if ('street' not in levels or args.get('is_bus_line') or args.get('is_ferry_line')
            or _AI_BUILD_LOAN is not None):
        return levels

    def stops(way, ends) -> float:   # (the first stations, dearer or cheaper with the track there)
        people = getattr(ops.get_map(), 'population', None) or {}
        return sum(_ai_station_cost_each(ops) * track_level_cost_factor(
            way[k], people.get(tuple(int(round(c)) for c in points[k][:2]), 0)) for k in ends)
    try:
        if kind == 'create_line':
            points, commuter = list(args['points']), bool(args.get('commuter_rail'))
            if not commuter and _decide_ai_rail_service_type(points) == 'light':
                return levels
            price = lambda way: ops.get_effective_cost_for_player(
                player, ops.calculate_line_cost(points, way)['cost']) + stops(way, (0, -1))
        else:
            from ai_specialties import _rail_vehicle_class
            name, at_end = args['line_name'], args['extend_from_end']
            line = (ops.get_map().get_lines_by_name() or {}).get(name)
            service = _ai_line_service_type(name, line) if line is not None else 'light'
            if (service == 'light' or _line_is_bus(line) or _line_is_ferry(line)
                    or any(_rail_vehicle_class(v) == 'light' for v in line.vehicles or [])):
                return levels
            commuter, new = service == 'commuter', list(args['additional_points'])
            points = [ops.get_line_route_including_extensions(name)[-1 if at_end else 0]] + new
            price = lambda way: ops.get_effective_cost_for_player(
                player, ops.calculate_extend_cost(name, new, at_end, way)['cost']) + stops(way, (-1,))
        if len(levels) != len(points) - 1:
            return levels
        cheapest = price(levels)
        losses = AI_OFF_STREET_LOSS_YEARS_HELD * max(0.0, -float(getattr(player, 'last_year_net', 0) or 0))
        extra = AI_OFF_STREET_SPARE_MONEY_SHARE * (ops.get_player_money(player) - cheapest - losses)
        if extra <= 0:
            return levels
        for factor in AI_STREET_SHUN_FACTORS:
            way = ops.cheapest_track_levels(points, levels, player, street_factor=factor,
                                            ground_share=AI_COMMUTER_GROUND_COST_SHARE if commuter else 1.0)
            if way != levels and price(way) - cheapest <= extra:
                return way
    except ValueError:
        pass
    return levels


def _ai_wire_light_rail(ops, player) -> list:
    """A light rail line from before the trolley gets its overhead wire once the company can easily
    pay for it (one line a turn), so it can run trolleys. Returns (action, result) pairs."""
    if 'overhead' not in ops.new_line_upgrades() or getattr(player, '_ai_losing_money', False):
        return []
    lines = ops.get_map_lines() or {}
    waiting = {(b.get('data') or {}).get('line_name') for b in ops.get_build_queue() or [] if b.get('player') is player}
    for name in player.get_line_names() or []:
        line = lines.get(name)
        if (line is None or _line_is_bus(line) or _line_is_ferry(line) or name in waiting
                or getattr(line, 'has_overhead_wire', False) or _ai_line_service_type(name, line) != 'light'):
            continue
        price = ops.calculate_upgrade_cost(line, ['overhead'])['cost']
        if price * 5 > ops.get_player_money(player):
            continue
        try:
            result = ops.submit_move(player, 'upgrade_line', line_name=name, upgrades=['overhead'])
        except Exception:
            continue
        return [('upgrade_line', {'line': name, 'upgrades': ['overhead'], 'cost': price})] if result else []
    return []


AI_BUSWAY_PAYBACK_YEARS = 8     # a busway must earn its price back in this many years of faster rides
AI_BUSWAY_MIN_TRAFFIC = 1.15    # it is only looked at where buses take this many times longer than on empty streets


def _ai_build_busway(ops, player) -> list:
    """A separated busway for the bus line where taking the buses out of the traffic should bring in the most
    for its price, when that repays it within AI_BUSWAY_PAYBACK_YEARS and the company can easily pay
    (one line a turn). Returns (action, result) pairs."""
    import ridership_matrix
    if 'busway' not in ops.new_line_upgrades(is_bus_line=True) or getattr(player, '_ai_losing_money', False):
        return []
    lines, year, best = ops.get_map_lines() or {}, int(ops.get_year()), None
    for name in player.get_line_names() or []:
        line = lines.get(name)
        if (line is None or not _line_is_bus(line) or not line.vehicles or line.traffic('peak') < AI_BUSWAY_MIN_TRAFFIC
                or len(line.get_stations() or []) < 2 or 'busway' not in ops.get_available_line_upgrades(line)):
            continue
        price = ops.calculate_upgrade_cost(line, ['busway'])['cost']
        if price * 5 > ops.get_player_money(player):
            continue
        if _ai_turn_time_low(ops, 10.0):
            break
        stuck, earned = ops.line_ride_speed(line), []
        fleet = [float(v.average_speed) for v in line.vehicles if getattr(v, 'average_speed', 0)]
        for speed in (stuck, len(fleet) / sum(1.0 / s for s in fleet)):
            fare = ops.planned_line_fare(year, line.route_length_miles(), speed)
            earned.append(fare * ridership_matrix.estimate_planned_route_riders(
                ops, [tuple(p[:2]) for p in line.get_route()], year, speed_mph=speed, vehicles=len(line.vehicles), fare=fare,
                stops=[(float(st.get_x()), float(st.get_y())) for st in ops.line_stations_in_order(line)],
                exclude_lines=(name,), seats=ops._planned_vehicle_seats(player, True), pace=line.running_pace()))
        worth = (earned[1] - earned[0]) * ops.fare_keep_share(player) * AI_BUSWAY_PAYBACK_YEARS / price
        if worth >= 1.0 and (best is None or worth > best[0]):
            best = (worth, name, price)
    if best is None:
        return []
    try:
        result = ops.submit_move(player, 'upgrade_line', line_name=best[1], upgrades=['busway'])
    except Exception:
        return []
    return [('upgrade_line', {'line': best[1], 'upgrades': ['busway'], 'cost': best[2]})] if result else []


def _ai_new_line_upgrades(ops, player, points: list) -> list:
    """What a new rail line is built with, once invented: a third rail for in-city rail (subway
    cars), overhead wire for the others, when the company can easily pay for it."""
    from ai_specialties import CITY_RAIL
    wanted = ['thirdrail' if _AI_TURN_SPECIALTY == CITY_RAIL else 'overhead']
    if not getattr(player, 'is_ai', False) or wanted[0] not in ops.new_line_upgrades():
        return []
    price = ops.line_upgrade_price(_route_polyline_length(points), wanted)
    return wanted if price * 5 <= ops.get_player_money(player) else []


def _ai_submit_build(ops, player, kind: str, **args):
    """Submit a build move after checking it against the AI's own planning rules
    (Operations.check_build_plan): a plan that breaks them is dropped, as if refused.
    No new line while a finished one runs no vehicle (_ai_idle_lines_block_new_lines)."""
    if kind == 'create_line':
        idle = _ai_idle_lines_block_new_lines(ops, player)
        if idle:
            return {'success': False, 'error_message': f'{idle[0]} runs no vehicles yet'}
    if args.get('elevation_levels'):
        args['elevation_levels'] = _ai_track_levels(ops, player, kind, args)
    if kind == 'create_line' and not args.get('is_bus_line') and not args.get('is_ferry_line'):
        args['upgrades'] = _ai_new_line_upgrades(ops, player, args.get('points') or [])
    check = getattr(ops, 'check_build_plan', None)
    if callable(check):
        cheapest = args.get('elevation_levels')
        if cheapest and kind in ('create_line', 'extend_line'):
            args['elevation_levels'] = _ai_levels_off_the_street(ops, player, kind, args)
            if args['elevation_levels'] != cheapest:
                try:
                    verdict = check(player, kind, **args)
                    fits = not (isinstance(verdict, dict) and verdict.get('success') is False)
                except ValueError:
                    fits = False
                if not fits:    # (the dearer track breaks a rule: the cheapest then)
                    args['elevation_levels'] = cheapest
        verdict = check(player, kind, **args)   # (raises ValueError for a broken rule)
        if isinstance(verdict, dict) and verdict.get('success') is False:
            return verdict
    return ops.submit_move(player, kind, **args)


def _ai_set_schedule(ops, line, period: str, value) -> None:
    """Set (outside a turn) or plan (during a turn) one period of a line's schedule."""
    plan = getattr(ops, '_ai_schedule_plan', None) if ops is not None else None
    if isinstance(plan, dict) and getattr(line, 'name', None):
        plan.setdefault(line.name, {})[period] = value
        return
    if value == AI_SCHEDULE_MAX:
        value = line.get_max_frequency_per_hour(period)
    if ops is not None:
        ops.submit_move(ops.get_line_owner(line), 'set_schedule', line=line, schedule={period: float(value or 0)})
    else:
        line.set_schedule_frequency(period, float(value or 0))


def _ai_planned_schedule(ops, line) -> dict:
    """The line's schedule with this turn's planned changes."""
    sched = dict(getattr(line, 'schedule', None) or {})
    plan = getattr(ops, '_ai_schedule_plan', None) if ops is not None else None
    if isinstance(plan, dict):
        for period, value in (plan.get(getattr(line, 'name', None)) or {}).items():
            sched[period] = line.get_max_frequency_per_hour(period) if value == AI_SCHEDULE_MAX else float(value or 0)
    return sched


def _ai_apply_schedule_plan(ops, player) -> list:
    """End of an AI turn: change each planned line's schedule once. Returns the lines changed
    [{'line', 'peak', 'off_peak', 'night'}]."""
    plan = getattr(ops, '_ai_schedule_plan', None)
    ops._ai_schedule_plan = None
    if not isinstance(plan, dict) or not plan:
        return []
    game_map = ops.get_map()
    map_lines = (game_map.get_lines_by_name() or {}) if game_map else {}
    own = set(player.get_line_names() or [])
    out = []
    for name, periods in plan.items():
        line = map_lines.get(name)
        if line is None or name not in own or not hasattr(line, 'set_schedule_frequency'):
            continue
        before = dict(getattr(line, 'schedule', None) or {})
        for period, value in periods.items():
            try:
                target = line.get_max_frequency_per_hour(period) if value == AI_SCHEDULE_MAX else float(value or 0)
                ops.submit_move(player, 'set_schedule', line=line, schedule={period: target})
            except Exception:
                pass
        after = dict(line.schedule)
        if any(abs(float(after.get(p, 0) or 0) - float(before.get(p, 0) or 0)) > 1e-9 for p in ('peak', 'off_peak', 'night')):
            out.append({'line': name, **{p: float(after.get(p, 0) or 0) for p in ('peak', 'off_peak', 'night')}})
    return out


def _ai_line_has_no_schedule(line, ops=None) -> bool:
    sched = _ai_planned_schedule(ops, line) if ops is not None else (getattr(line, 'schedule', None) or {})
    return all(float(sched.get(p, 0) or 0) <= 0 for p in ('peak', 'off_peak', 'night'))


def _ai_assign_vehicle(ops, player, game_map, line_name: str, line) -> bool:
    if _line_is_bus(line):
        _try_assign_unassigned_bus_to_line(ops, player, line_name)
    elif _line_is_ferry(line):
        _try_assign_unassigned_ferry_to_line(ops, player, line_name)
    else:
        _ai_try_assign_first_trainset_to_line(ops, player, game_map, line_name)
    return bool(getattr(line, 'vehicles', None))


def _ai_line_vehicle_class(line_name: str, line) -> str:
    """Kind of vehicle that suits the line's service (see ai_specialties.vehicle_score)."""
    from ai_specialties import vehicle_class_for_service
    return vehicle_class_for_service(_ai_line_service_type(line_name, line), is_bus=_line_is_bus(line))


def _ai_owns_free_vehicle_of_class(ops, player, wanted: str) -> bool:
    from ai_specialties import _rail_vehicle_class
    try:
        free = list(ops.get_unassigned_trainsets(player) or [])
    except Exception:
        return False
    return any(_rail_vehicle_class(t) == wanted for t in free)


def _ai_multiple_unit_choice(ops, player, sale, budget: float):
    """(cars, price, preview trainset) for the largest multiple unit of this listing the AI can
    pay for within ``budget``, or None. (A multiple unit's size is picked when it is bought.)"""
    from vehicle import Trainset
    from vehicle_presets import multiple_unit_car
    try:
        options = ops.multiple_unit_purchase_options(sale, player, ops.get_year())
    except Exception:
        return None
    affordable = [(cars, price) for cars, _seats, price in options if price <= budget]
    if not affordable:
        return None
    cars, price = affordable[-1]
    loco = sale.get_item()
    return cars, price, Trainset.multiple_unit(loco, multiple_unit_car(loco), cars)


def _ai_vehicle_offers(ops, player, line, wanted: str, *, only_matching: bool = False,
                       budget_share: float = 0.5) -> list:
    """Affordable marketplace vehicles for the line (within ``budget_share`` of the company's
    money), best-suited first."""
    from ai_specialties import _rail_vehicle_class, vehicle_score
    from vehicle import Bus as BusVehicle, Locomotive, Trainset, is_multiple_unit
    want = BusVehicle if _line_is_bus(line) else Trainset
    current_year = ops.get_year()
    budget = int(ops.get_player_money(player) * float(budget_share))
    try:
        items = ops.game.get_marketplace().get_available_items(current_year) or []
    except Exception:
        items = []
    offers = []
    for sale in items:
        vehicle = sale.get_item() if hasattr(sale, 'get_item') else None
        unit_price = None
        if want is Trainset and is_multiple_unit(vehicle):
            # A multiple unit: the largest one within the budget.
            choice = _ai_multiple_unit_choice(ops, player, sale, budget)
            if choice is None:
                continue
            _cars, unit_price, vehicle = choice
        elif (want is Trainset and isinstance(vehicle, Locomotive)
                and not getattr(vehicle, 'can_have_railcars', False)):
            # Self-propelled units (horse cars, streetcars, subway cars) run on their own.
            vehicle = Trainset(locomotive=vehicle, cars=[])
        elif not isinstance(vehicle, want):
            continue
        if only_matching and (want is not Trainset or _rail_vehicle_class(vehicle) != wanted):
            continue
        if want is Trainset and not _ai_trainset_can_run(ops, vehicle, line):
            continue   # (needs a wire or third rail the line does not have)
        try:
            price = unit_price if unit_price is not None else ops.get_effective_marketplace_price_for_player(
                player, sale.get_price(current_year))
        except Exception:
            continue
        if price <= budget:
            offers.append((-vehicle_score(wanted, vehicle, price), price, id(sale), sale))
    return [o[3] for o in sorted(offers, key=lambda o: (o[0], o[1], o[2]))]


def _ai_buy_vehicle_for_line(ops, player, line, wanted: str, *, only_matching: bool = False,
                             worth_it: bool = False) -> bool:
    """Buy the best-suited affordable vehicle for the line. True if one was bought. ``worth_it``:
    see _ai_buy_vehicle_sale."""
    refused = {}   # (model: the least price it would not pay at; other copies as dear are not tried)
    for sale in _ai_vehicle_offers(ops, player, line, wanted, only_matching=only_matching):
        item = sale.get_item()
        engine = getattr(item, 'locomotive', None) or item
        model = (type(item).__name__, getattr(engine, 'name', None), getattr(engine, 'purchase_year', None),
                 tuple(getattr(car, 'name', None) for car in getattr(item, 'cars', None) or ()))
        price = float(sale.get_price(ops.get_year()) or 0)
        if model in refused and price >= refused[model]:
            continue
        if _ai_buy_vehicle_sale(ops, player, sale, worth_it=worth_it):
            return True
        refused[model] = price
    return False


def _ai_buy_vehicle_sale(ops, player, sale, budget_share: float = 0.5, *, worth_it: bool = False) -> bool:
    """Buy a marketplace vehicle; a self-propelled locomotive becomes a one-unit trainset, and a
    multiple unit is bought as large as the budget allows (half the company's money).
    ``worth_it``: the caller already knows that a train pays, counting the riders it will bring."""
    from vehicle import Bus, Locomotive, Trainset, is_multiple_unit
    item = sale.get_item() if hasattr(sale, 'get_item') else None
    if isinstance(item, Bus) and _ai_spare_road_or_water_vehicle(player, ops.get_map(), 'buses', Bus) is not None:
        return False   # (a spare bus of its own comes first)
    unit_size = None
    train, price = item, None
    if is_multiple_unit(item):
        choice = _ai_multiple_unit_choice(ops, player, sale, int(ops.get_player_money(player) * float(budget_share)))
        if choice is None:
            return False
        unit_size, price, train = choice
    elif isinstance(item, Locomotive):
        train = Trainset(locomotive=item, cars=[])
    if isinstance(train, Trainset) and not worth_it:
        # A train is bought only when it will pay (a line that has none, or a profit gain that
        # repays its price): every trainset costs upkeep and property tax, used or not.
        try:
            if price is None:
                price = ops.get_effective_marketplace_price_for_player(player, sale.get_price(ops.get_year()))
            if not _ai_trainset_purchase_pays(ops, player, train, float(price), int(ops.get_year())):
                return False
        except Exception:
            return False
    try:
        ops.submit_move(player, 'buy_vehicle', sale_item=sale, unit_size=unit_size)
    except Exception:
        return False
    if unit_size is not None:
        return True
    if isinstance(item, Locomotive) and not getattr(item, 'can_have_railcars', False):
        loco = item if item in (getattr(player, 'locomotives', None) or []) else None
        if loco is None:
            same = [l for l in (getattr(player, 'locomotives', None) or []) if getattr(l, 'name', None) == item.name]
            loco = same[-1] if same else None
        if loco is not None:
            try:
                ops.submit_move(player, 'assemble_trainset', locomotive=loco, railcars=[])
            except Exception:
                return False
    return True


AI_RETIRE_TRAIN_WEAR = 0.5        # an AI replaces a train this worn (70 years old: see game_presets)
AI_RETIRE_TRAIN_FORCE_WEAR = 0.8  # and sells one this worn even with no replacement (it loses money)
AI_RETIRE_TRAINS_PER_TURN = 2


def _ai_retire_worn_out_trains(ops, player, game_map) -> list:
    """Sell the company's most worn-out trains (from AI_RETIRE_TRAIN_WEAR), each after putting a
    replacement on its line; a line's last train only goes without one when it is worn past
    AI_RETIRE_TRAIN_FORCE_WEAR. At most AI_RETIRE_TRAINS_PER_TURN a turn. Returns the sales."""
    if not hasattr(ops, 'old_train_wear'):
        return []
    year = ops.get_year()
    lines = game_map.get_lines_by_name() or {}
    worn = sorted(
        ((ops.old_train_wear(ts, year), ts) for ts in list(getattr(player, 'trainsets', None) or [])),
        key=lambda item: -item[0],
    )
    out = []
    for wear, ts in worn:
        if wear < AI_RETIRE_TRAIN_WEAR or len(out) >= AI_RETIRE_TRAINS_PER_TURN or _ai_turn_time_low(ops, 20.0):
            break
        line_name = ts.get_line_assignment() if hasattr(ts, 'get_line_assignment') else None
        line = lines.get(line_name) if line_name else None
        if line is not None:
            others = [v for v in (getattr(line, 'vehicles', None) or []) if v is not ts]
            replaced = False
            # The replacement joins the line first: a younger spare train, else one bought.
            spares = [v for v in (ops.get_unassigned_trainsets(player) or [])
                      if v is not ts and ops.old_train_wear(v, year) < AI_RETIRE_TRAIN_WEAR
                      and not ops.trainset_in_maintenance(v)]
            for spare in spares:
                try:
                    r = _ai_assign_move(ops, player, 'trainset', trainset=spare, line_name=line_name)
                except Exception:
                    continue
                if not (isinstance(r, dict) and r.get('success') is False) and spare in (line.vehicles or []):
                    replaced = True
                    break
            if not replaced:
                try:
                    count = len(others)
                    for sale in _ai_vehicle_offers(ops, player, line, _ai_line_vehicle_class(line_name, line)):
                        if not _ai_buy_vehicle_sale(ops, player, sale):
                            continue
                        _ai_try_assign_first_trainset_to_line(ops, player, game_map, line_name)
                        break
                    replaced = len([v for v in (line.vehicles or []) if v is not ts]) > count
                except Exception:
                    replaced = False
            if not replaced and not others and wear < AI_RETIRE_TRAIN_FORCE_WEAR:
                continue
        try:
            result = ops.submit_move(player, 'sell_trainset', trainset=ts)
        except Exception:
            continue
        if isinstance(result, dict) and result.get('success', True) is not False:
            out.append(dict(result, age=ops.train_age(ts, year), line=line_name))
    return out


def _ai_put_vehicle_on_line(ops, player, game_map, line_name: str, line) -> bool:
    """Put a vehicle that suits the line on it: a free one of the right kind, else buy the
    best-suited affordable one, else any free vehicle."""
    if _line_is_ferry(line):
        # Ferry lines run boats: a spare one, else buy the one it should earn the most with. Never trains.
        from vehicle import Ferry as FerryVessel
        if _ai_assign_vehicle(ops, player, game_map, line_name, line):
            return True
        if _ai_buy_road_or_water_vehicle(ops, player, FerryVessel, 'ferries', AI_FULL_LINE_CASH_RESERVE, line) is None:
            return False
        return _ai_assign_vehicle(ops, player, game_map, line_name, line)
    wanted = _ai_line_vehicle_class(line_name, line)
    if (_line_is_bus(line) or _ai_owns_free_vehicle_of_class(ops, player, wanted)) and _ai_assign_vehicle(
        ops, player, game_map, line_name, line,
    ):
        return True
    for sale in _ai_vehicle_offers(ops, player, line, wanted):
        if not _ai_buy_vehicle_sale(ops, player, sale):
            continue
        # One purchase only: if the new vehicle cannot go on the line, buying more will not help.
        return _ai_assign_vehicle(ops, player, game_map, line_name, line)
    return _ai_assign_vehicle(ops, player, game_map, line_name, line)


def ai_enact_schedules_on_ready_lines(ops, player, line_names: list = None) -> list:
    """Put every AI line with 2+ completed stations into service, and keep it there.

    For each such line without vehicles or without a timetable (damaged lines too: their
    intact pieces still run): assign a vehicle (buying one if none is free, at most one try a
    year per line, with an engineer for a train when none is spare), then set the
    profit-based schedule, or AI_MIN_SERVICE_SCHEDULE when that is zero.
    Returns [{'line', 'peak', 'off_peak', 'night'}] for lines that got a schedule.
    """
    if ops is None or player is None or not getattr(player, 'is_ai', False):
        return []
    game_map = ops.get_map()
    map_lines = (game_map.get_lines_by_name() or {}) if game_map else {}
    current_year = ops.get_year()
    out = []
    for ln in (line_names or player.get_line_names()):
        line = map_lines.get(ln)
        if line is None or _line_complete_station_count(line) < 2:
            continue
        if not ops.line_is_ready_to_earn(line, player):
            continue
        if getattr(line, 'vehicles', None) and not _ai_line_has_no_schedule(line, ops):
            continue
        if not getattr(line, 'vehicles', None):
            if ops.get_game().line_still_being_built(ln):
                continue  # (no vehicle goes on it until its last section is built)
            if getattr(line, '_ai_vehicle_try_year', None) == current_year:
                continue  # (tried this year: buying again would not help)
            line._ai_vehicle_try_year = current_year
            if _ai_put_vehicle_on_line(ops, player, game_map, ln, line):
                _ai_rent_engineer_for_new_train(ops, player, line, current_year)
        if not getattr(line, 'vehicles', None) or not hasattr(line, 'set_schedule_frequency'):
            continue
        try:
            targets = ops.compute_max_affordable_ai_schedule(line, current_year) or {}
        except Exception:
            targets = {}
        if all(float(targets.get(p, 0) or 0) <= 0 for p in ('peak', 'off_peak', 'night')):
            targets = dict(AI_MIN_SERVICE_SCHEDULE)
        for period in ('peak', 'off_peak', 'night'):
            try:
                _ai_set_schedule(ops, line, period, float(targets.get(period, 0) or 0))
            except Exception:
                pass
        if not _ai_line_has_no_schedule(line, ops):
            planned = _ai_planned_schedule(ops, line)
            out.append({'line': ln, **{p: float(planned.get(p, 0) or 0) for p in ('peak', 'off_peak', 'night')}})
    return out


def _ai_rent_engineer_for_new_train(ops, player, line, current_year: int) -> bool:
    """A train just put on ``line`` needs a driver: rent an engineer when the company has more
    trains assigned than engineers (else the year end takes a train off). Buses and boats
    need none. True if one was rented."""
    from vehicle import Trainset
    from worker import ENGINEER
    if not any(isinstance(v, Trainset) for v in (getattr(line, 'vehicles', None) or [])):
        return False
    try:
        if int(player.get_assigned_trainsets_count() or 0) <= int(player.get_engineer_count() or 0):
            return False
        if ops.player_has_active_worker_strike(player):
            return False
        if ops.calculate_worker_rental_cost(ENGINEER, 1, current_year) > ops.get_player_money(player):
            return False
        ops.submit_move(player, 'rent_workers', worker_type=ENGINEER, quantity=1)
        return True
    except Exception:
        return False


def ai_staff_line_repairs(ops, player) -> list:
    """Put construction workers on every disaster repair the company has queued.

    A damaged line runs only in pieces until it is rebuilt, and a repair job moves only while
    workers are assigned to it. The company rents construction workers up to one per line job
    it has queued (as many as it has the money for) and makes sure every repair job has at
    least one, taking one from the job with the most when none is free.
    Returns [('rent_workers', {...})] when it rented any.
    """
    from worker import CONSTRUCTION_WORKER
    if ops is None or player is None:
        return []
    try:
        queue = list(ops.get_build_queue() or [])
    except Exception:
        return []
    mine = [b for b in queue if b.get('player') is player and ops.build_needs_construction_workers(b)]
    repairs = [b for b in mine if b.get('type') == 'line_repair']
    if not repairs:
        return []
    out = []
    year = int(ops.get_year())
    try:
        strike = ops.player_has_active_worker_strike(player)
    except Exception:
        strike = False
    short = len(mine) - int(ops.get_player_construction_worker_count(player) or 0)
    if short > 0 and not strike:
        try:
            each = float(ops.calculate_worker_rental_cost(CONSTRUCTION_WORKER, 1, year) or 0)
            money = float(ops.get_player_money(player) or 0)
            short = min(short, _ai_workers_to_hire(ops, player, CONSTRUCTION_WORKER))
            n = short if each <= 0 else min(short, int(money // each))
            if n > 0:
                ops.submit_move(player, 'rent_workers', worker_type=CONSTRUCTION_WORKER, quantity=n)
                out.append(('rent_workers', {'worker': CONSTRUCTION_WORKER.name, 'quantity': n}))
        except Exception:
            pass
    try:
        ops.submit_move(player, 'auto_assign_workers')
    except Exception:
        pass
    for job in repairs:
        if int(job.get('assigned_workers') or 0) > 0:
            continue
        # Repairs come before new building: take a worker from another repair with more than
        # one, else from any building job.
        donors = [b for b in mine if b is not job and (
            int(b.get('assigned_workers') or 0) > 1
            or (b.get('type') != 'line_repair' and int(b.get('assigned_workers') or 0) > 0))]
        if not donors:
            continue
        donor = max(donors, key=lambda b: (b.get('type') != 'line_repair', int(b.get('assigned_workers') or 0)))
        donor['assigned_workers'] = int(donor['assigned_workers']) - 1
        job['assigned_workers'] = 1
    return out


def _lines_needing_schedule_timetable(map_lines: dict, player, ops) -> list:
    """Lines with trainsets and two stations but no timetable yet."""
    names = []
    for ln in player.get_line_names():
        line = map_lines.get(ln)
        if not line or not ops or not ops.line_is_ready_to_earn(line, player):
            continue
        if not getattr(line, 'vehicles', None):
            continue
        sched = getattr(line, 'schedule', None) or {}
        if all(float(sched.get(period, 0) or 0) <= 0 for period in ('peak', 'off_peak', 'night')):
            names.append(ln)
    return names


def _line_needs_trainset_assignment(map_lines: dict, line_name: str, ops=None, player=None) -> bool:
    """True when a line can earn (2+ built stations, build complete) but has no vehicles."""
    line = map_lines.get(line_name) if map_lines else None
    if ops is not None and player is not None and hasattr(ops, 'line_is_ready_to_earn'):
        if not ops.line_is_ready_to_earn(line, player):
            return False
    elif not _line_has_two_complete_stations(map_lines, line_name):
        return False
    if not line:
        return False
    if _line_is_bus(line) and ops is not None and not ops.bus_lines_available():
        return False  # no bus exists yet: the line waits without holding up anything else
    vehicles = getattr(line, 'vehicles', None) or []
    return len(vehicles) == 0


AI_TRAINSET_PAYBACK_YEARS = 8  # a purchased trainset must earn its price back within this


def _ai_spare_engineers(ops, player) -> int:
    """Engineers the player has beyond those already driving assigned trainsets."""
    if player is None:
        return 0
    try:
        known = None if ops.__dict__.get('_move_depth') else ops.__dict__.setdefault('_ai_train_sums', {})
        assigned = known.get(id(player)) if known is not None else None
        if assigned is None:
            assigned = int(ops.get_player_assigned_trainsets_count(player) or 0)
            if known is not None:
                known[id(player)] = assigned   # (until a move other than hiring an engineer)
    except Exception:
        assigned = 0
    return int(player.get_engineer_count() or 0) - assigned


def _ai_engineer_annual_cost(ops, year: int, player=None) -> float:
    from worker import ENGINEER
    try:
        if player is not None:
            return ops.engineer_yearly_pay(player, year)
        return float(ops.calculate_worker_rental_cost(ENGINEER, 1, year))
    except Exception:
        return float(ENGINEER.get_yearly_cost(year))


# A line that filled its seats may have many more would-be riders than it carried: the ridership
# model says how many, up to this many times last year's riders (it grows again next year).
AI_FULL_LINE_DEMAND_GROWTH = 3.0
AI_FULL_LINE_SEAT_SHARE = 0.9     # riders at this share of the year's seats: the line was full


def _ai_line_demand(ops, line) -> int:
    """Riders a year who would use the line if it had the seats: last year's riders, and for a line
    that was full what the ridership model expects (see AI_FULL_LINE_DEMAND_GROWTH)."""
    riders = int(ops.get_line_previous_year_ridership(line) or 0)
    if riders <= 0:
        return 0
    seats = float(ops.get_line_annual_capacity(line) or 0)
    if seats <= 0 or riders < AI_FULL_LINE_SEAT_SHARE * seats:
        return riders
    n = len(line.vehicles)
    known = getattr(ops, '_ai_full_line_demand', None)
    if known is None:
        known = ops._ai_full_line_demand = {}
    key = (line.name, int(ops.get_year()), n)
    if key not in known:
        known[key] = _ai_line_riders_with_vehicles(ops, line, n)
    return max(riders, int(min(known[key], AI_FULL_LINE_DEMAND_GROWTH * riders)))


def _ai_vehicle_model(vehicle) -> tuple:
    """What tells one vehicle's costs, seats and speed from another's: the values of its engine
    and cars. A vehicle that has a line of its own is only like itself."""
    def values(thing):
        return tuple((k, v) for k, v in vars(thing).items()
                     if k != 'object_id' and (v is None or isinstance(v, (str, int, float))))
    engine = getattr(vehicle, 'locomotive', None)
    return (type(vehicle), values(vehicle), type(engine), values(engine) if engine is not None else (),
            tuple(values(car) for car in getattr(vehicle, 'cars', None) or ()),
            id(vehicle) if getattr(vehicle, 'line_assignment', None) else 0)


def _ai_additional_trainset_net(ops, line, year: int, trainset=None, already=(), model=None) -> float:
    """Yearly profit change from putting one more trainset on a line (on top of the trainsets
    in ``already``, ones the company has set aside for it but not yet put on).

    = _ai_trainset_fares_less_costs
      minus an engineer's salary when the owner has no spare engineer to drive it.
    Returns 0 when the line has no ridership record yet: without demand data another
    train is a guess, and the first one already runs.

    The first part is worked out once for each line and model of train until a move changes the
    game (moves._inside forgets the sums). ``model``: the train's _ai_vehicle_model, when known.
    """
    if not line or not getattr(line, 'vehicles', None) or ops is None:
        return 0.0
    if ops.__dict__.get('_move_depth'):
        net = _ai_trainset_fares_less_costs(ops, line, year, trainset, already)
    else:
        known = ops.__dict__.setdefault('_ai_train_sums', {})
        fleet = tuple(line.vehicles)
        already = tuple(already or ())
        key = (id(line), int(year), int(ops.get_year()), tuple(map(id, fleet)), tuple(map(id, already)),
               tuple((getattr(line, 'schedule', None) or {}).items()), getattr(line, 'fare', None),
               model or _ai_vehicle_model(trainset if trainset is not None else fleet[0]))
        if key not in known:
            # (the vehicles are kept with the sum, so that their ids stay theirs)
            known[key] = (_ai_trainset_fares_less_costs(ops, line, year, trainset, already),
                          line, fleet, already, trainset)
        net = known[key][0]
    if net is None:
        return 0.0
    owner = getattr(line, 'owner', None)
    if owner is not None and _ai_spare_engineers(ops, owner) <= 0:
        net -= _ai_engineer_annual_cost(ops, year, owner)
    return net


def _ai_more_frequent_fares(ops, line, fleet: int) -> float:
    """Extra fares a year (before tax) from the riders one vehicle more than ``fleet`` should attract
    by coming more often at the peak: last year's peak riders scaled by the ridership model, within
    the seats. 0 once the line runs AI_SERVICE_GROWTH_TARGET_PEAK trains an hour, or when unknown."""
    from game_presets import CAPACITY_PERIOD
    n = len(getattr(line, 'vehicles', None) or [])
    if n <= 0 or not hasattr(line, 'busy_vehicles'):
        return 0.0
    top = float(line.get_max_frequency_per_hour(CAPACITY_PERIOD) or 0)
    busy = float(line.busy_vehicles(CAPACITY_PERIOD))
    if top <= 0 or busy <= 0 or top * fleet / n >= AI_SERVICE_GROWTH_TARGET_PEAK:
        return 0.0
    history = ops._year_end_history()
    last = (history.get(max(history)) or {}) if history else {}
    riders = float((last.get('ridership') or {}).get(line.name, 0) or 0)
    by_period = (getattr(ops, 'last_line_period_riders', None) or {}).get(line.name) or {}
    counted = sum(float(v or 0) for v in by_period.values())
    if counted > 0:
        riders *= float(by_period.get(CAPACITY_PERIOD, 0) or 0) / counted
    now = _ai_line_riders_with_vehicles(ops, line, busy)
    if riders <= 0 or now <= 0:
        return 0.0
    share = float(line.busy_vehicles(CAPACITY_PERIOD, top)) / n
    seats = float((ops.get_line_capacity_by_period(line) or {}).get(CAPACITY_PERIOD, 0) or 0)

    def expected(vehicles):
        growth = min(AI_SERVICE_MAX_RIDER_GROWTH, _ai_line_riders_with_vehicles(ops, line, vehicles * share) / now)
        carried = riders * growth
        return min(carried, max(riders, seats * vehicles * share / busy)) if seats > 0 else carried
    return max(0.0, expected(fleet + 1) - expected(fleet)) * float(ops.get_line_fare(line) or 0)


def _ai_trainset_fares_less_costs(ops, line, year: int, trainset=None, already=()) -> Optional[float]:
    """Extra fare revenue at full service with one more trainset on the line (the larger of what it
    brings with demand held at last year's ridership, more seats for the same riders, and what the
    riders its more frequent service should attract pay, _ai_more_frequent_fares), minus that trainset's real yearly cost (maintenance, fuel, property
    tax, rent for other companies' track). None when the line has no ridership record yet."""
    try:
        demand = _ai_line_demand(ops, line)
    except Exception:
        demand = 0
    if demand <= 0:
        return None
    extra = trainset if trainset is not None else line.vehicles[0]
    try:
        base = list(line.vehicles) + list(already or ())
        # (its fares without the train are the same whichever train is thought of)
        known = {} if ops.__dict__.get('_move_depth') else ops.__dict__.setdefault('_ai_train_sums', {})
        key = ('fares now', id(line), int(year), tuple(map(id, base)), bool(already), demand,
               tuple((getattr(line, 'schedule', None) or {}).items()), getattr(line, 'fare', None))
        if key not in known:
            known[key] = (ops.estimate_line_gross_at_full_service(line, year, vehicles=base, demand=demand) if already
                          else ops.estimate_line_gross_at_full_service(line, year, demand=demand), line, base)
        now = known[key][0]
        more = ops.estimate_line_gross_at_full_service(
            line, year, vehicles=base + [extra], demand=demand,
        )
        extra_fares = max(float(more - now), _ai_more_frequent_fares(ops, line, len(base)))
        return (extra_fares * ops.fare_keep_share(getattr(line, 'owner', None), year, against_costs=True)
                - float(ops.trainset_annual_cost(extra, year)) - ops.train_line_upkeep(extra, year, line)
                - _ai_train_rent(ops, line, year))
    except Exception:
        return None


def _line_benefits_from_additional_trainset(line, ops=None, year: int = None, trainset=None) -> bool:
    """True when one more trainset on this line raises yearly profit (not just capacity)."""
    if not line or not getattr(line, 'vehicles', None):
        return False
    if ops is None:
        return False
    y = int(ops.get_year() if year is None else year)
    return _ai_additional_trainset_net(ops, line, y, trainset) > 0.0


def _ai_trainset_purchase_pays(ops, player, vehicle, price: float, year: int) -> bool:
    """True when buying this trainset is justified: a ready rail line has no train at all,
    or some line's profit gain repays the price within AI_TRAINSET_PAYBACK_YEARS. Never while
    the company has a spare trainset of its own left over after every rail line has its first
    one: that one is used instead."""
    game_map = ops.get_map()
    map_lines = (game_map.get_lines_by_name() or {}) if game_map else {}
    spares = list(ops.get_unassigned_trainsets(player) or [])
    free = len(spares)
    running = []
    for ln in player.get_line_names():
        line = map_lines.get(ln)
        if line is None or _line_is_bus(line) or _line_is_ferry(line):
            continue
        if not getattr(line, 'vehicles', None):
            # Needs its first train (now or once its stations open) and none is spare (or
            # none of the spare ones can run on it).
            # Its own train back from the workshop next year is reason to wait, too.
            if ops.line_trains_in_workshop(line):
                continue
            if free <= 0 or not any(_ai_trainset_can_run(ops, t, line) for t in spares):
                return True
            free -= 1
            continue
        running.append(line)
    if free > 0:
        return False   # (a spare trainset of its own can take the place)
    model = _ai_vehicle_model(vehicle) if running and vehicle is not None else None
    for line in running:
        gain = _ai_additional_trainset_net(ops, line, year, vehicle, model=model)
        if gain > 0.0 and price <= gain * AI_TRAINSET_PAYBACK_YEARS:
            return True
    return False


AI_IDLE_TRAINSET_CONFIRM_YEARS = 1   # an unused trainset is sold once it has been of no profitable use this long
AI_IDLE_TRAINSET_MAX_YEARS = 3   # ...and in any case once it has run on no line this many years in a row


def _ai_idle_trainsets_with_use(ops, player, idle: list, year: int, needing: list) -> set:
    """The ids of the idle trainsets the company has a profitable use for. One goes to each rail
    line of its that has no train (``needing``); the rest are handed out one at a time to the
    rail line where one more train adds the most yearly profit, counting the ones already handed
    to it (_ai_additional_trainset_net), until no line gains from another. So a single line short
    of one train keeps one spare, not every spare."""
    game_map = ops.get_map()
    lines = (game_map.get_lines_by_name() or {}) if game_map else {}
    used = set()
    rest = list(idle)
    for _name in needing:
        if not rest:
            break
        used.add(id(rest.pop(0)))
    rails = [lines[n] for n in (player.get_line_names() or []) if n in lines
             and not _line_is_bus(lines[n]) and not _line_is_ferry(lines[n])
             and getattr(lines[n], 'vehicles', None)]
    claimed = {id(line): [] for line in rails}
    gain = {}
    for ts in rest:
        for line in rails:
            if id(line) not in gain:
                gain[id(line)] = _ai_additional_trainset_net(ops, line, year, ts, claimed[id(line)])
        best = max(rails, key=lambda l: gain[id(l)], default=None)
        if best is None or gain[id(best)] <= 0.0:
            break
        used.add(id(ts))
        claimed[id(best)].append(ts)
        del gain[id(best)]   # (worked out again with this one counted)
    return used


def _ai_one_more_vehicle_pays(ops, player, line) -> bool:
    """Is one more of the company's own buses or boats worth running on the line? Always on a line
    that has none; else when the riders more frequent service should bring
    (_ai_more_frequent_fares) pay more than running it at the peak, its upkeep and an engineer."""
    from game_presets import CAPACITY_PERIOD, HOURS_PER_YEAR, SCHEDULE_PERIOD_YEAR_FRACTIONS
    vehicles = list(getattr(line, 'vehicles', None) or [])
    if not vehicles:
        return True
    try:
        year = int(ops.get_year())
        fares = (_ai_more_frequent_fares(ops, line, len(vehicles))
                 * ops.fare_keep_share(player, year, against_costs=True))
        if fares <= 0:
            return False
        top = float(line.get_max_frequency_per_hour(CAPACITY_PERIOD) or 0)
        hours = SCHEDULE_PERIOD_YEAR_FRACTIONS.get(CAPACITY_PERIOD, 0) * HOURS_PER_YEAR
        cost = (float(line.busy_vehicles(CAPACITY_PERIOD, top)) / len(vehicles) * hours
                * float(ops.get_schedule_operating_cost_per_train_hour(year, line) or 0))
        cost += _ai_vehicle_upkeep(vehicles[0])
        cost += ops.train_line_upkeep(vehicles[0], line=line)
        if _ai_spare_engineers(ops, player) <= 0:
            cost += _ai_engineer_annual_cost(ops, year, player)
        return fares > AI_SERVICE_TRIAL_MARGIN * cost
    except Exception:
        return False


def ai_sell_idle_buses_and_boats(ops, player) -> list:
    """Sell the company's buses and boats that have run on no line for
    AI_IDLE_TRAINSET_CONFIRM_YEARS (the 'sell_vehicle' move a person can make too). Of each kind it
    keeps one spare for each of its lines, built or being built, that has no vehicle, and at least
    one. Returns the names sold."""
    from vehicle import Bus as BusVehicle
    if ops is None or not getattr(player, 'is_ai', False):
        return []
    year = int(ops.get_year())
    lines = ops.get_map().get_lines_by_name() or {}
    idle = list(ops.get_unassigned_road_and_water_vehicles(player) or [])
    idle_ids = {id(v) for v in idle}
    for v in list(getattr(player, 'buses', None) or []) + list(getattr(player, 'ferries', None) or []):
        if id(v) not in idle_ids:
            v._ai_idle_since = None
        elif getattr(v, '_ai_idle_since', None) is None:
            v._ai_idle_since = year
    coming = [b.get('data') or {} for b in ops.get_build_queue() or []
              if b.get('player') is player and b.get('type') == 'line']
    sold = []
    for is_bus, is_kind, flag in ((True, _line_is_bus, 'is_bus_line'), (False, _line_is_ferry, 'is_ferry_line')):
        empty = {n for n in player.get_line_names() or []
                 if n in lines and is_kind(lines[n]) and not getattr(lines[n], 'vehicles', None)}
        empty |= {d.get('name') for d in coming if d.get(flag) and d.get('name') not in lines}
        spares = [v for v in idle if isinstance(v, BusVehicle) == is_bus]
        # (the newest models are kept)
        spares.sort(key=lambda v: -int(getattr(v, 'year_introduced', 0) or 0))
        for v in spares[max(1, len(empty)):]:
            if year - int(v._ai_idle_since) < AI_IDLE_TRAINSET_CONFIRM_YEARS:
                continue
            try:
                ops.submit_move(player, 'sell_vehicle', vehicle=v)
                sold.append(getattr(v, 'name', 'vehicle'))
            except Exception:
                continue
    return sold


def ai_sell_unprofitable_idle_trainsets(ops, player) -> list:
    """Sell trainsets that run on no line and have had no profitable use for
    AI_IDLE_TRAINSET_CONFIRM_YEARS: no rail line of the company's lacks a train (or is being
    built) and none would make more money with one more, counting the other spares
    (_ai_idle_trainsets_with_use); or that have run on no line for AI_IDLE_TRAINSET_MAX_YEARS
    in a row, whatever they might earn. A trainset found of no use is marked
    with the year; it is sold at a later turn if it is still of no use (with the same sell
    move a person uses). A company with no rail line yet, built or being built, keeps its
    trains. Returns the names of the trainsets sold."""
    if ops is None or not getattr(player, 'is_ai', False):
        return []
    idle = list(ops.get_unassigned_trainsets(player) or [])
    if not idle:
        return []
    year = int(ops.get_year())
    game_map = ops.get_map()
    lines = (game_map.get_lines_by_name() or {}) if game_map else {}
    # Rail lines that will need a train: finished ones with none, and ones still being built.
    needing = [n for n in (player.get_line_names() or []) if n in lines
               and not _line_is_bus(lines[n]) and not _line_is_ferry(lines[n])
               and not getattr(lines[n], 'vehicles', None)]
    try:
        for build in ops.get_build_queue() or []:
            data = build.get('data') or {}
            if (build.get('player') is player and build.get('type') == 'line' and data.get('name') not in lines
                    and not data.get('is_bus_line') and not data.get('is_ferry_line')):
                needing.append(data.get('name'))
    except Exception:
        pass
    has_rail = any(not _line_is_bus(lines[n]) and not _line_is_ferry(lines[n])
                   for n in (player.get_line_names() or []) if n in lines)
    if not has_rail and not needing:
        # No rail line yet, built or being built: nothing has shown that a train is of no use.
        for ts in idle:
            ts._ai_unused_since = None
        return []
    sold = []
    useful = _ai_idle_trainsets_with_use(ops, player, idle, year, needing)
    idle_ids = {id(ts) for ts in idle}
    for ts in getattr(player, 'trainsets', None) or []:
        if id(ts) not in idle_ids:
            ts._ai_idle_since = None   # (running on a line)
    for ts in idle:
        if getattr(ts, '_ai_idle_since', None) is None:
            ts._ai_idle_since = year
        # A spare that has sat unused for years has shown it cannot be used (no engineer to
        # drive it, no room on the line), whatever the estimate says it could earn.
        stale = year - int(ts._ai_idle_since) >= AI_IDLE_TRAINSET_MAX_YEARS
        if id(ts) in useful and not stale:
            ts._ai_unused_since = None
            continue
        if stale:
            ts._ai_unused_since = ts._ai_idle_since
        since = getattr(ts, '_ai_unused_since', None)
        if since is None:
            ts._ai_unused_since = year
            continue
        if year - int(since) < AI_IDLE_TRAINSET_CONFIRM_YEARS:
            continue
        try:
            result = ops.submit_move(player, 'sell_trainset', trainset=ts)
        except Exception:
            continue
        if result is None or result.get('success', True) is not False:
            sold.append(getattr(getattr(ts, 'locomotive', None), 'name', None) or 'trainset')
    return sold


def _ai_network_revenue_ready(map_lines: dict, player, ops) -> bool:
    """Every complete line has at least one trainset and a non-zero timetable."""
    ready = [
        ln for ln in player.get_line_names()
        if map_lines.get(ln) and ops and ops.line_is_ready_to_earn(map_lines.get(ln), player)
    ]
    if not ready:
        return True
    for ln in ready:
        line = map_lines.get(ln)
        if not getattr(line, 'vehicles', None):
            return False
        sched = getattr(line, 'schedule', None) or {}
        if all(float(sched.get(period, 0) or 0) <= 0 for period in ('peak', 'off_peak', 'night')):
            return False
    return True


def _try_assign_additional_trainsets(
    ops,
    player,
    game_map,
    current_year: int,
    spendable: int,
    min_spendable_for_station: int,
) -> Optional[tuple]:
    """Assign unassigned trainsets to operational lines that can use more capacity."""
    map_lines = game_map.get_lines_by_name() if game_map and hasattr(game_map, 'get_lines_by_name') else {}
    if not ops.get_unassigned_trainsets(player):
        return None
    candidates = []
    for ln in player.get_line_names():
        line = map_lines.get(ln)
        if not line or not ops.line_is_ready_to_earn(line, player):
            continue
        if len(getattr(line, 'vehicles', None) or []) == 0:
            continue
        if _line_benefits_from_additional_trainset(line, ops, current_year):
            candidates.append((ln, len(line.vehicles)))
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[1])
    eng = int(player.get_engineer_count() or 0)
    asg = int(ops.get_player_assigned_trainsets_count(player) if hasattr(ops, 'get_player_assigned_trainsets_count') else 0)
    if asg >= eng and spendable > min_spendable_for_station:
        # The candidates' profit test already counts this engineer's salary.
        rent_result = _try_rent_engineer_for_assignment(
            ops, player, current_year, spendable, game_map, for_additional_trainset=True,
        )
        if rent_result:
            return ('rent_workers', rent_result)
    for ln, _count in candidates:
        assign_result = _ai_try_assign_trainset_to_line(
            ops, player, game_map, ln, require_empty_line=False,
        )
        if assign_result:
            return ('assign_trainset', assign_result)
    return None


def _try_set_schedules_for_ready_lines(
    ops,
    player,
    game_map,
    *,
    line_names: list = None,
    force_line_names: set = None,
    schedule_kwargs: dict = None,
) -> Optional[tuple]:
    """Return set_schedule action when timetables need updating."""
    map_lines = game_map.get_lines_by_name() if game_map and hasattr(game_map, 'get_lines_by_name') else {}
    names = line_names
    if names is None:
        names = _lines_needing_schedule_timetable(map_lines, player, ops)
    if not names:
        return None
    kwargs = dict(schedule_kwargs or {})
    updates = _adjust_ai_schedules(
        ops,
        player,
        game_map,
        line_names=names,
        force_line_names=force_line_names or set(names),
        **kwargs,
    )
    if updates:
        return ('set_schedule', {'lines': updates})
    return None


def _try_mandatory_network_growth_action(
    ops,
    player,
    game_map,
    current_year: int,
    *,
    spendable: int,
    min_spendable_for_station: int,
    min_extend_spendable: int,
    route_extend_ok: bool,
    extension_profit_gate: bool,
    points_with_pop: list,
    rng: random.Random,
    preset,
    focus: str,
    any_line_needs_stations: bool,
    lines_requiring_extension_for_station: list,
    schedule_kwargs: dict,
    line_build_complete: bool = False,
) -> Optional[tuple]:
    """Mandatory order: trainsets → schedule → more trainsets → schedule → stations → extend."""
    map_lines = game_map.get_lines_by_name() if game_map and hasattr(game_map, 'get_lines_by_name') else {}
    lines = player.get_line_names()
    if not lines:
        return None

    lines_needing_first_trainset = [
        ln for ln in lines
        if _line_needs_trainset_assignment(map_lines, ln, ops=ops, player=player)
    ]
    if lines_needing_first_trainset:
        assign_action = _try_assign_trainsets_for_ready_lines(
            ops, player, game_map, current_year, spendable, min_spendable_for_station,
            allow_repeat=True,
        )
        if assign_action:
            return assign_action
        # Buy when no spare trainset can run on the waiting line (one that needs wiring the
        # line lacks does not count), or the line would wait forever.
        if not _ai_usable_unassigned_trainsets(ops, player, game_map):
            buy = _try_buy_marketplace(
                ops, player, current_year, spendable, focus,
                rng=rng, allow_rolling_stock=True,
            )
            if buy:
                return ('buy', buy)
        return None

    schedule_action = _try_set_schedules_for_ready_lines(
        ops, player, game_map, schedule_kwargs=schedule_kwargs,
    )
    if schedule_action:
        return schedule_action

    extra_assign = _try_assign_additional_trainsets(
        ops, player, game_map, current_year, spendable, min_spendable_for_station,
    )
    if extra_assign:
        return extra_assign
    wants_more_stock = any(
        map_lines.get(ln)
        and ops.line_is_ready_to_earn(map_lines.get(ln), player)
        and _line_benefits_from_additional_trainset(map_lines.get(ln), ops, current_year)
        for ln in lines
    )
    if wants_more_stock and not (ops.get_unassigned_trainsets(player) or []):
        buy = _try_buy_marketplace(
            ops, player, current_year, spendable, focus,
            rng=rng, allow_rolling_stock=True,
        )
        if buy:
            return ('buy', buy)

    ready_operational = [
        ln for ln in lines
        if map_lines.get(ln)
        and ops.line_is_ready_to_earn(map_lines.get(ln), player)
        and getattr(map_lines.get(ln), 'vehicles', None)
    ]
    if ready_operational:
        retune_schedule = _try_set_schedules_for_ready_lines(
            ops, player, game_map,
            line_names=ready_operational,
            force_line_names=set(ready_operational),
            schedule_kwargs=schedule_kwargs,
        )
        if retune_schedule:
            return retune_schedule

    if any_line_needs_stations and spendable >= _inflate_econ(ops, current_year, 500):
        lines_with_station_count = []
        for ln in lines:
            line = map_lines.get(ln)
            if not line:
                continue
            stations = line.get_stations() if hasattr(line, 'get_stations') else []
            lines_with_station_count.append((ln, line, len(stations)))
        lines_with_station_count.sort(key=lambda x: x[2])
        for line_name, line, station_count in lines_with_station_count:
            if station_count >= 2:
                continue
            min_spacing = _get_ai_station_spacing(line_name=line_name, line=line)
            pt = _pick_station_point(
                ops, game_map, line_name, line, points_with_pop, set(),
                min_spacing=min_spacing, player=player,
            )
            if pt:
                name = _generate_ai_station_name(ops, game_map, pt[0], pt[1], current_year, line_name=line_name)
                r = _try_ai_add_station(ops, player, line_name, name, pt[0], pt[1])
                if r:
                    r['line_name'] = line_name
                    r['station_name'] = name
                    r['point'] = (pt[0], pt[1])
                    return ('add_station', r)

    extend_action = _try_mandatory_extend_completed_lines(
        ops, player, game_map, current_year, spendable, min_extend_spendable,
        route_extend_ok, extension_profit_gate, points_with_pop, rng, preset,
        lines_requiring_extension_for_station, line_build_complete=line_build_complete,
    )
    if extend_action:
        return extend_action
    return None


def _try_assign_trainsets_for_ready_lines(
    ops,
    player,
    game_map,
    current_year: int,
    spendable: int,
    min_spendable_for_station: int,
    *,
    results: list = None,
    allow_repeat: bool = False,
) -> Optional[tuple]:
    """Rent an engineer if needed and assign the first ready unassigned trainset."""
    map_lines = game_map.get_lines_by_name() if game_map and hasattr(game_map, 'get_lines_by_name') else {}
    ready = [
        ln for ln in player.get_line_names()
        if _line_needs_trainset_assignment(map_lines, ln, ops=ops, player=player)
    ]
    if not ready:
        return None
    if not allow_repeat and results and any(a == 'assign_trainset' for a, _ in results):
        return None
    unassigned = list(ops.get_unassigned_trainsets(player) or []) if ops else []
    if not unassigned:
        return None
    eng = int(player.get_engineer_count() or 0)
    asg = int(ops.get_player_assigned_trainsets_count(player) if hasattr(ops, 'get_player_assigned_trainsets_count') else 0)
    if asg >= eng and spendable > min_spendable_for_station:
        rent_result = _try_rent_engineer_for_assignment(
            ops, player, current_year, spendable, game_map,
        )
        if rent_result:
            return ('rent_workers', rent_result)
    for ln in ready:
        assign_result = _ai_try_assign_first_trainset_to_line(ops, player, game_map, ln)
        if assign_result:
            return ('assign_trainset', assign_result)
    return None
# OSM street builds: treat segments as duplicate only when they are very close.
# Keep aligned with the preset/ops overlap expectations to avoid excessive retry churn.
AI_STREET_DUPLICATE_OVERLAP_GRID = 0.5
MAX_FIRST_LINE_LENGTH_GRID = 2.0
# Cap all new lines (smaller lines + more extensions = faster growth)
MAX_LINE_LENGTH_GRID = 2.5
# AI stations must be at least 600m apart (same line or different lines)
MIN_STATION_SPACING_GRID = 0.6


# Service-aware spacing (grid units). Buses stop more often; commuter rail stops less often.
AI_BUS_STOP_SPACING_GRID = 0.35
# Express buses skip more stops than locals but remain closer than rail locals.
AI_BUS_EXPRESS_STOP_SPACING_GRID = 0.52
AI_LOCAL_STOP_SPACING_GRID = 0.60
# Population anchors count only within this radius; line endpoints must sit here too.
AI_POPULATION_ANCHOR_RADIUS_GRID = 1.0
AI_EXPRESS_STOP_SPACING_GRID = 0.95
AI_COMMUTER_STOP_SPACING_GRID = 1.35
# Light rail (trolleys, horse cars) on a map of unknown scale; else its specialty's
# stop_spacing_miles (a quarter mile).
AI_LIGHT_RAIL_STOP_SPACING_GRID = 0.5
# Commuter/express buses: stops this far apart inside the clusters at each end of the route.
AI_COMMUTER_BUS_CLUSTER_STOP_SPACING_GRID = 0.35


def _ai_spacing_for_service(service: str, *, is_bus: bool) -> Optional[float]:
    """Minimum gap between stops for a service type (None when the type is unknown)."""
    if service == "commuter_bus":
        return AI_COMMUTER_BUS_CLUSTER_STOP_SPACING_GRID
    if service == "light":
        from ai_specialties import LIGHT_RAIL, stop_spacing_grid
        close = stop_spacing_grid(LIGHT_RAIL, _AI_TURN_MAP) if _AI_TURN_MAP is not None else None
        return close or AI_LIGHT_RAIL_STOP_SPACING_GRID
    if is_bus:
        return AI_BUS_EXPRESS_STOP_SPACING_GRID if service == "express" else AI_BUS_STOP_SPACING_GRID
    if service == "commuter":
        # Commuter rail stops a few miles apart (the specialty's spacing, in this map's scale).
        from ai_specialties import COMMUTER_RAIL, stop_spacing_grid
        wide = stop_spacing_grid(COMMUTER_RAIL, _AI_TURN_MAP) if _AI_TURN_MAP is not None else None
        return max(AI_COMMUTER_STOP_SPACING_GRID, wide or 0.0)
    return {
        "commuter": AI_COMMUTER_STOP_SPACING_GRID,
        "express": AI_EXPRESS_STOP_SPACING_GRID,
        "local": AI_LOCAL_STOP_SPACING_GRID,
    }.get(service)


def _ai_line_service_type(line_name: str = "", line=None) -> str:
    """Service type recorded for a line: on the line itself (kept in saves), else this session."""
    from ai_specialties import line_service_type
    return line_service_type(line, line_name) or ""


def _ai_record_line_service_type(ops, line_name: str, service_type: str) -> None:
    if not line_name or not service_type:
        return
    _AI_LINE_SERVICE_TYPE[line_name] = service_type
    try:
        line = (ops.get_map().get_lines_by_name() or {}).get(line_name) if ops is not None else None
    except Exception:
        line = None
    if line is not None:
        line._ai_service_type = service_type
# Year-1 two-point fallback: only a single short OSM block edge, never a long chord.
AI_FIRST_TURN_MAX_STREET_EDGE_GRID = AI_MAX_STRAIGHT_LAND_SEGMENT_GRID
# Persist AI-decided rail service type for station spacing decisions.
from ai_specialties import LINE_SERVICE_TYPES as _AI_LINE_SERVICE_TYPE  # shared with operations
# Completed extensions per line name: AIs extend every line once before opening new ones.
_AI_LINE_EXTEND_COUNT: dict[str, int] = {}


# Cache expensive first-turn OSM corridor sampling so multi-AI openers on street maps do not time out.
_AI_FIRST_TURN_OSM_SEGMENTS_CACHE: dict[tuple, list] = {}
# Pre-validated segment polylines (cheap checks only) per cache_key — avoids O(n^2) create_line_complete.
_AI_FIRST_TURN_OSM_CANDIDATES_CACHE: dict[tuple, list] = {}
_AI_FIRST_TURN_MAX_CREATE_ATTEMPTS = 3
_AI_FIRST_TURN_MAX_CANDIDATES = 4
_AI_FIRST_TURN_BRUTE_SAMPLES = 1
_AI_FIRST_TURN_ALT_SAMPLES = 1
_AI_FIRST_TURN_SEED_TRIES = 1
_AI_FIRST_TURN_SEED_TRIES_CROWDED = 2


def _osm_points_close(a, b, tol: float = 0.06) -> bool:
    ax, ay = float(a[0]), float(a[1])
    bx, by = float(b[0]), float(b[1])
    return math.hypot(bx - ax, by - ay) <= tol


def _osm_is_consecutive_street_edge(pts: list, source_seeded: list, tol: float = 0.06) -> bool:
    """True when a 2-point route is one OSM graph edge along the source corridor."""
    if not pts or len(pts) != 2 or not source_seeded or len(source_seeded) < 2:
        return False
    a, b = pts[0], pts[-1]
    for i in range(len(source_seeded) - 1):
        sa, sb = source_seeded[i], source_seeded[i + 1]
        if _osm_points_close(a, sa, tol) and _osm_points_close(b, sb, tol):
            return True
        if _osm_points_close(a, sb, tol) and _osm_points_close(b, sa, tol):
            return True
    return False


def _osm_polyline_length(pts: list) -> float:
    if len(pts) < 2:
        return 0.0
    t = 0.0
    for i in range(len(pts) - 1):
        ax, ay = float(pts[i][0]), float(pts[i][1])
        bx, by = float(pts[i + 1][0]), float(pts[i + 1][1])
        t += math.hypot(bx - ax, by - ay)
    return t


def _osm_trim_polyline_to_max_len(pts: list, max_len: float, min_len: float) -> Optional[list]:
    if len(pts) < 2:
        return None
    work = [(float(p[0]), float(p[1])) for p in pts]
    plen = _osm_polyline_length(work)
    while len(work) > 2 and plen > max_len:
        work.pop()
        plen = _osm_polyline_length(work)
    if plen > max_len and len(work) == 2:
        ax, ay = work[0]
        bx, by = work[1]
        d = math.hypot(bx - ax, by - ay)
        if d < 1e-9:
            return None
        t = min(1.0, max_len / d)
        work[1] = (ax + t * (bx - ax), ay + t * (by - ay))
        plen = _osm_polyline_length(work)
    if plen < min_len:
        return None
    return work


def _osm_first_turn_endpoints_viable(game_map, a, b) -> bool:
    return (
        _ai_population_at_anchor(game_map, float(a[0]), float(a[1])) > 0
        and _ai_population_at_anchor(game_map, float(b[0]), float(b[1])) > 0
    )


def _ai_point_in_water(
    game_map, preset_name: str, x: float, y: float, *, for_route_validation: bool = False,
) -> bool:
    """Water check for AI route planning. Use for_route_validation=True only at create-time endpoint checks."""
    if preset_name:
        from map_preset_loader import preset_has_water_areas
        if not preset_has_water_areas(preset_name):
            return False
    ts = getattr(game_map, 'tile_system', None)
    use_osm = bool(getattr(game_map, 'use_osm', False))
    skip_osm = not for_route_validation
    if ts and use_osm:
        try:
            return bool(ts.is_point_in_water(x, y, skip_osm=skip_osm))
        except TypeError:
            return bool(ts.is_point_in_water(x, y))
    if not preset_name:
        return False
    from map_preset_loader import preset_has_water_areas, preset_is_point_in_water
    if not preset_has_water_areas(preset_name):
        return False
    try:
        return bool(preset_is_point_in_water(preset_name, x, y, game_map, skip_osm=True))
    except TypeError:
        return bool(preset_is_point_in_water(preset_name, x, y, game_map))


def _ai_station_point_not_in_water(game_map, x: float, y: float) -> bool:
    """AI stops must not be placed in water."""
    if not game_map:
        return False
    preset_name = getattr(game_map, 'map_preset_name', None) or ''
    return not _ai_point_in_water(game_map, preset_name, float(x), float(y), for_route_validation=False)


def _ai_osm_street_routing_data_available(game_map, preset_name: str = '') -> bool:
    """True when preset OSM street geometry is loaded (spatial index has cells)."""
    preset_name = preset_name or getattr(game_map, 'map_preset_name', None) or ''
    if not preset_name:
        return False
    try:
        from map_preset_loader import preset_has_road_support
        if not preset_has_road_support(preset_name):
            return False
    except Exception:
        return False
    try:
        from map_preset_loader import get_preset_road_utils
        road_utils = get_preset_road_utils(preset_name)
        road_utils._build_road_spatial_index(game_map)
        index = getattr(road_utils, '_ROAD_SPATIAL_INDEX', None)
        if index and len(index) > 0:
            return True
    except Exception:
        pass
    return False


def _ai_osm_route_passes_build_rules(
    game_map,
    route_points: list,
    current_year: int,
    preset_name: str = '',
    *,
    is_bus_line: bool = False,
    mandatory_opener: bool = False,
) -> bool:
    """True when an AI land route meets the build rules.

    Presets with OSM road data: the route follows street polylines, with connectors of at
    most 10 m between them; longer off-street segments only as water crossings that land on
    a street (rail only).  Other maps: majority on streets/water.
    """
    if not route_points or len(route_points) < 2:
        return False
    cy = int(current_year)
    preset_name = preset_name or getattr(game_map, 'map_preset_name', None) or ''

    from map_preset_loader import preset_has_road_support
    if preset_name and preset_has_road_support(preset_name):
        from ai_street_router import ai_route_violations
        from operations import _ai_route_has_backtracking
        if _ai_route_has_backtracking(route_points, game_map):
            return False
        return not ai_route_violations(
            game_map, route_points, cy, allow_water_crossing=not is_bus_line,
        )

    if _ai_route_is_axis_aligned_grid_shortcut(route_points):
        return False
    if mandatory_opener:
        return len(route_points) >= 3
    if is_bus_line:
        from operations import _route_has_off_street_bus_segment
        return not _route_has_off_street_bus_segment(
            game_map, route_points, skip_osm=True, current_year=cy,
        )
    if len(route_points) < 3:
        return False
    from operations import _ai_route_majority_on_streets_and_water
    return _ai_route_majority_on_streets_and_water(
        game_map, route_points, cy, skip_osm=True,
    )


def _ai_route_segment_is_water_crossing(
    game_map, preset_name: str, x1: float, y1: float, x2: float, y2: float,
) -> bool:
    """Fast water-crossing probe for AI route shaping (no blocking OSM queries)."""
    p1_w = _ai_point_in_water(game_map, preset_name, x1, y1, for_route_validation=False)
    p2_w = _ai_point_in_water(game_map, preset_name, x2, y2, for_route_validation=False)
    if p1_w and p2_w:
        return True
    mid_x = (x1 + x2) / 2
    mid_y = (y1 + y2) / 2
    if not p1_w and not p2_w and _ai_point_in_water(game_map, preset_name, mid_x, mid_y, for_route_validation=False):
        return True
    return False


def _ai_route_has_water_crossing(points: list, game_map, preset_name: str) -> bool:
    if not points or len(points) < 2 or not preset_name:
        return False
    for i in range(len(points) - 1):
        x1, y1 = float(points[i][0]), float(points[i][1])
        x2, y2 = float(points[i + 1][0]), float(points[i + 1][1])
        if _ai_route_segment_is_water_crossing(game_map, preset_name, x1, y1, x2, y2):
            return True
    return False


def _ai_water_shore_points_on_chord(p1, p2, game_map, preset_name: str):
    """Return (entry, exit) land/shore points bounding open water on a chord, or (None, None)."""
    x1, y1 = float(p1[0]), float(p1[1])
    x2, y2 = float(p2[0]), float(p2[1])
    if not _ai_route_segment_is_water_crossing(game_map, preset_name, x1, y1, x2, y2):
        return (None, None)
    n = 32
    samples = []
    for k in range(n + 1):
        t = k / n
        sx = x1 + t * (x2 - x1)
        sy = y1 + t * (y2 - y1)
        samples.append(((sx, sy), _ai_point_in_water(game_map, preset_name, sx, sy)))
    water_idx = [i for i, (_pt, w) in enumerate(samples) if w]
    if not water_idx:
        return (None, None)
    first_w = water_idx[0]
    last_w = water_idx[-1]
    entry_i = max(0, first_w - 1)
    exit_i = min(n, last_w + 1)
    while entry_i > 0 and _ai_point_in_water(
        game_map, preset_name, samples[entry_i][0][0], samples[entry_i][0][1],
    ):
        entry_i -= 1
    while exit_i < n and _ai_point_in_water(
        game_map, preset_name, samples[exit_i][0][0], samples[exit_i][0][1],
    ):
        exit_i += 1
    return samples[entry_i][0], samples[exit_i][0]


def _ai_resolve_water_crossing_segment(p1, p2, game_map, preset_name: str, current_year: int) -> list:
    """Prefer historic bridge geometry; otherwise straight chord from shore to shore only."""
    ax, ay = float(p1[0]), float(p1[1])
    bx, by = float(p2[0]), float(p2[1])
    if not _ai_route_segment_is_water_crossing(game_map, preset_name, ax, ay, bx, by):
        return [(ax, ay), (bx, by)]
    entry, exit_pt = _ai_water_shore_points_on_chord(p1, p2, game_map, preset_name)
    if entry is None or exit_pt is None:
        return [(ax, ay), (bx, by)]
    bridge_pts = []
    try:
        from map_preset_loader import get_preset_bridge_polyline_between_shores
        bridge_pts = get_preset_bridge_polyline_between_shores(
            preset_name, game_map, entry, exit_pt, current_year, max_points=12,
        ) or []
    except Exception:
        bridge_pts = []
    if bridge_pts and len(bridge_pts) >= 2:
        return [(float(p[0]), float(p[1])) for p in bridge_pts]
    return [(float(entry[0]), float(entry[1])), (float(exit_pt[0]), float(exit_pt[1]))]


def _ai_normalize_route_water_crossings(
    points: list, game_map, preset_name: str, current_year: int,
) -> list:
    """Clip water crossings to shore-to-shore chords and prefer existing bridge polylines."""
    if not points or len(points) < 2 or not preset_name:
        return list(points) if points else []
    try:
        from map_preset_loader import preset_has_water_areas
        if not preset_has_water_areas(preset_name):
            return [(float(p[0]), float(p[1])) for p in points]
    except Exception:
        return [(float(p[0]), float(p[1])) for p in points]
    out = [(float(points[0][0]), float(points[0][1]))]
    for i in range(1, len(points)):
        p2 = (float(points[i][0]), float(points[i][1]))
        resolved = _ai_resolve_water_crossing_segment(
            out[-1], p2, game_map, preset_name, current_year,
        )
        if len(resolved) >= 2:
            if math.hypot(resolved[0][0] - out[-1][0], resolved[0][1] - out[-1][1]) < 1e-05:
                out.extend(resolved[1:])
            else:
                out.extend(resolved)
        else:
            out.append(p2)
    deduped = [out[0]]
    for p in out[1:]:
        if math.hypot(p[0] - deduped[-1][0], p[1] - deduped[-1][1]) > 1e-05:
            deduped.append(p)
    return deduped


def _ai_split_route_at_water_boundaries(
    points: list, game_map, preset_name: str, current_year: int,
) -> list:
    """Split a route into consecutive land and open-water chunks for separate line builds."""
    from map_preset_loader import preset_has_water_areas

    pts = [(float(p[0]), float(p[1])) for p in (points or [])]
    if len(pts) < 2 or not preset_name or not preset_has_water_areas(preset_name):
        return [{'points': pts, 'is_ferry': False}] if len(pts) >= 2 else []

    seg_ferry = [
        _ai_segment_qualifies_as_ferry(pts[i], pts[i + 1], game_map, preset_name)
        for i in range(len(pts) - 1)
    ]
    chunks = []
    start = 0
    while start < len(seg_ferry):
        is_ferry = seg_ferry[start]
        end = start
        while end < len(seg_ferry) and seg_ferry[end] == is_ferry:
            end += 1
        chunk_pts = pts[start:end + 1]
        if is_ferry and len(chunk_pts) >= 2:
            resolved = _ai_resolve_water_crossing_segment(
                chunk_pts[0], chunk_pts[-1], game_map, preset_name, current_year,
            )
            if len(resolved) >= 2:
                chunk_pts = [(float(p[0]), float(p[1])) for p in resolved]
        if len(chunk_pts) >= 2:
            chunks.append({'points': chunk_pts, 'is_ferry': is_ferry})
        start = end
    return chunks


def _ai_build_route_chunks_as_lines(
    ops,
    player,
    game_map,
    chunks: list,
    preset_name: str,
    current_year: int,
    rng: random.Random,
    *,
    base_line_name: str = None,
    use_bus: bool = False,
    use_fast_path: bool = True,
    budget: int = None,
) -> Optional[dict]:
    """Queue separate land and ferry lines for each chunk of a route that crosses water."""
    if not chunks:
        return None
    last_result = None
    base = base_line_name or _generate_ai_line_name(
        player, rng, ops=ops, route_points=chunks[0]['points'], current_year=current_year,
    )
    taken = _ai_collect_taken_line_names(ops) if ops else set()
    for idx, ch in enumerate(chunks):
        pts = ch['points']
        if len(pts) < 2:
            continue
        is_ferry = bool(ch.get('is_ferry'))
        if is_ferry:
            line_name = _ai_pick_unused_line_name(
                _ai_line_name_alternatives(base, is_ferry=True),
                taken,
                {_line_name_base_key(n) for n in taken},
            )
            if not line_name:
                line_name = _generate_ai_line_name(
                    player, rng, ops=ops, route_points=pts, current_year=current_year,
                )
            elev = ['water'] * (len(pts) - 1)
            plen = _route_polyline_length(pts)
            cost = max(15, int(FERRY_LENGTH_COST_PER_UNIT * plen * _ai_line_cost_factor(True)))
            if (budget is not None and cost > budget) or not _ai_can_afford_line_with_two_stations(ops, player, cost):
                continue
            cost_info = {
                'cost': cost, 'length': plen, 'points_count': len(pts), 'elevation_levels': elev,
            }
            snapshot = _ai_build_snapshot(ops, player)
            try:
                result = _ai_submit_build(ops, player, 'create_line', name=line_name, points=pts, elevation_levels=elev,
                    is_ferry_line=True, is_bus_line=False,
                )
            except Exception:
                result = None
            if not _ai_line_create_result_ok(result):
                continue
            if not _ai_open_line_with_two_stations(
                ops, player, line_name, pts, is_bus_line=False, service_type="commuter", is_ferry_line=True,
            ):
                _ai_withdraw_new_builds(ops, player, snapshot)  # no room for its two terminals
                continue
            result['line_name'] = line_name
            result['points'] = pts
            result['is_ferry_line'] = True
            last_result = result
            taken.add(line_name)
            continue

        if idx == 0:
            line_name = base
        else:
            line_name = _generate_ai_line_name(
                player, rng, ops=ops, route_points=pts, current_year=current_year,
            )
            if line_name in taken:
                alt = _ai_pick_unused_line_name(
                    _ai_line_name_alternatives(base, is_ferry=False), taken,
                    {_line_name_base_key(n) for n in taken},
                )
                if alt:
                    line_name = alt
        use_bus_chunk = bool(use_bus)
        elev = _get_safe_elevation_levels(pts, game_map, preset_name, base='street', year=int(ops.get_year()))
        plen = _route_polyline_length(pts)
        unit_mult = 0.5 * 1.5 if use_bus_chunk else 1.5
        cost = max(15, int(plen * 225 * unit_mult))
        from operations import _ai_route_off_street_cost_multiplier
        cost = max(cost, int(round(cost * _ai_route_off_street_cost_multiplier(
            game_map, pts, current_year, is_bus_line=use_bus_chunk, skip_osm=True,
        ))))
        if budget is not None and cost > budget:
            continue
        cost_info = {
            'cost': cost, 'length': plen, 'points_count': len(pts), 'elevation_levels': elev,
        }
        snapshot = _ai_build_snapshot(ops, player)
        try:
            result = _ai_submit_build(ops, player, 'create_line', name=line_name, points=pts, elevation_levels=elev,
                is_ferry_line=False, is_bus_line=use_bus_chunk,
            )
        except Exception:
            result = None
        if not _ai_line_create_result_ok(result):
            continue
        if use_bus_chunk:
            bus_svc = _decide_ai_bus_service_type(pts)
            opened = _ai_open_line_with_two_stations(
                ops, player, line_name, pts, is_bus_line=True, service_type=bus_svc,
            )
            if opened:
                _try_assign_unassigned_bus_to_line(ops, player, line_name)
        else:
            rail_svc = _decide_ai_rail_service_type(pts)
            _ai_record_line_service_type(ops, line_name, rail_svc)
            opened = _ai_open_line_with_two_stations(
                ops, player, line_name, pts, is_bus_line=False, service_type=rail_svc,
            )
        if not opened:
            _ai_withdraw_new_builds(ops, player, snapshot)  # no room for its two stations
            continue
        result['line_name'] = line_name
        result['points'] = pts
        result['is_bus_line'] = use_bus_chunk
        taken.add(line_name)
        last_result = result
    return last_result


def _ai_trim_route_endpoints_off_water(
    points: list, game_map, preset_name: str, *, for_route_validation: bool = False,
) -> list:
    if not points or len(points) < 2 or not preset_name:
        return list(points) if points else []
    pts = [(float(p[0]), float(p[1])) for p in points]
    while len(pts) >= 2 and _ai_point_in_water(
        game_map, preset_name, pts[0][0], pts[0][1], for_route_validation=for_route_validation,
    ):
        pts = pts[1:]
    while len(pts) >= 2 and _ai_point_in_water(
        game_map, preset_name, pts[-1][0], pts[-1][1], for_route_validation=for_route_validation,
    ):
        pts = pts[:-1]
    return pts if len(pts) >= 2 else list(points)


def _ai_finalize_osm_route_points(
    points: list, game_map, preset_name: str, current_year: int, min_seg: float = None,
    ops=None, *, skip_osm_majority: bool = False, mandatory_opener: bool = False,
) -> Optional[list]:
    """Prepare OSM street geometry, then normalize water crossings (bridges / shore chords)."""
    if preset_name and _ai_osm_street_routing_data_available(game_map, preset_name):
        # Street-graph presets: geometry must stay exactly on the polylines, so vertices are
        # never dropped or re-chorded here; the route either complies as-is or is rejected.
        pts = _ai_round_route_points(points or [])
        if len(pts) < 2:
            return None
        if min_seg is not None and _osm_polyline_length(pts) < min_seg:
            return None
        if not _ai_osm_route_passes_build_rules(
            game_map, pts, int(current_year), preset_name, is_bus_line=False,
        ):
            return None
        return pts
    prepared = _ai_prepare_osm_route_points(points, game_map, min_seg)
    if not prepared:
        return None
    if not preset_name:
        return prepared
    if _ai_route_has_water_crossing(prepared, game_map, preset_name):
        prepared = _ai_normalize_route_water_crossings(
            prepared, game_map, preset_name, current_year,
        )
    trimmed = _ai_trim_route_endpoints_off_water(
        prepared, game_map, preset_name, for_route_validation=False,
    )
    if not trimmed or len(trimmed) < 3:
        return None
    from operations import (
        _ai_land_straight_limit_applies,
        _ai_route_has_backtracking,
        _ai_route_has_overlong_land_straight_segment,
    )

    if _ai_route_has_backtracking(trimmed, game_map):
        return None
    if not mandatory_opener and _ai_land_straight_limit_applies(game_map):
        if _ai_route_has_overlong_land_straight_segment(
            game_map, trimmed, skip_osm=True, current_year=int(current_year),
        ):
            return None
    if min_seg is not None:
        plen = sum(
            math.hypot(trimmed[i + 1][0] - trimmed[i][0], trimmed[i + 1][1] - trimmed[i][1])
            for i in range(len(trimmed) - 1)
        )
        if plen < min_seg:
            return None
    if mandatory_opener:
        return _ai_round_route_points(trimmed)
    if _ai_land_straight_limit_applies(game_map) and not skip_osm_majority:
        if not _ai_osm_route_passes_build_rules(
            game_map, trimmed, int(current_year), preset_name or '', is_bus_line=False,
            mandatory_opener=mandatory_opener,
        ):
            return None
    return _ai_round_route_points(trimmed)


def _ai_prepare_osm_route_points(points: list, game_map, min_seg: float = None) -> Optional[list]:
    """Drop OSM vertices that cause backtracking or illegal turns; keep street polylines only."""
    if not points or len(points) < 3:
        return None
    _pn = getattr(game_map, 'map_preset_name', None) or ''
    if _pn and _ai_osm_street_routing_data_available(game_map, _pn):
        # Street-graph presets: dropping vertices would pull the route off its polylines.
        pts = _ai_round_route_points(points)
        if len(pts) < 3 or (min_seg is not None and _osm_polyline_length(pts) < min_seg):
            return None
        return pts
    from operations import (
        _ai_route_has_backtracking,
        _route_exceeds_max_turn_except_water_corners,
    )

    def _route_ok(route_pts: list) -> bool:
        if _ai_route_has_backtracking(route_pts, game_map):
            return False
        try:
            from game_presets import MAX_TRAIN_ROUTE_TURN_DEGREES, ROUTE_TURN_CHECK_MIN_SEGMENT_GRID

            if _route_exceeds_max_turn_except_water_corners(
                game_map,
                route_pts,
                MAX_TRAIN_ROUTE_TURN_DEGREES,
                min_segment_grid=ROUTE_TURN_CHECK_MIN_SEGMENT_GRID,
                skip_osm=True,
            ):
                return False
        except Exception:
            return False
        return True

    pts = [_ai_round_grid_point(p) for p in points]
    if len(pts) < 3:
        return None

    # Keep full OSM street geometry when the entire polyline is valid.
    if _route_ok(pts):
        if min_seg is None or _osm_polyline_length(pts) >= min_seg:
            return pts

    simplified = [pts[0]]
    for p in pts[1:]:
        trial = simplified + [p]
        if _route_ok(trial):
            simplified.append(p)

    if len(simplified) >= 3 and _route_ok(simplified):
        if min_seg is None or _osm_polyline_length(simplified) >= min_seg:
            return simplified
    return None


def _ai_player_has_line_build_job(ops, player) -> bool:
    """True when the player owns a line or has line/line_extension work queued."""
    if player.get_line_names():
        return True
    if not ops or not hasattr(ops, 'get_build_queue'):
        return False
    return any(
        b.get('player') == player and b.get('type') in ('line', 'line_extension')
        for b in (ops.get_build_queue() or [])
    )


def _ai_needs_first_turn_line(
    ops,
    player,
    *,
    first_calendar_year: bool,
    ai_join_first_line_pending: bool,
) -> bool:
    """True when a living AI must queue its opener line this turn."""
    if not getattr(player, 'is_ai', False):
        return False
    if ops and hasattr(ops, 'is_player_eliminated') and ops.is_player_eliminated(player):
        return False
    if not (first_calendar_year or ai_join_first_line_pending):
        return False
    return not _ai_player_has_line_build_job(ops, player)


def _ai_build_snapshot(ops, player) -> tuple:
    """Money and queued jobs before an AI queues a line (see _ai_withdraw_new_builds)."""
    return int(ops.get_player_money(player)), {id(b) for b in (ops.get_build_queue() or [])}


def _ai_withdraw_new_builds(ops, player, snapshot: tuple) -> None:
    """Take back a line the AI just queued but could not open (no room for its two stations):
    cancel the jobs queued since ``snapshot`` the way a human cancels a build (Operations.cancel_build,
    half the cost back), so a failed attempt does not leave an unopenable line behind."""
    _money_before, queued_before = snapshot
    try:
        queue = ops.get_build_queue() or []
        new = [i for i, b in enumerate(queue) if id(b) not in queued_before and b.get('player') is player]
        for i in sorted(new, reverse=True):
            try:
                ops.submit_move(player, 'cancel_build', build_index=i)
            except Exception:
                pass
        if hasattr(ops, 'invalidate_ridership_cache'):
            ops.invalidate_ridership_cache()
    except Exception:
        pass


def _try_ai_two_point_line_build(
    ops,
    player,
    game_map,
    spendable: int,
    current_year: int,
    rng: random.Random,
    preset,
    *,
    existing_routes=None,
    points_with_pop=None,
    relaxed: bool = False,
) -> Optional[dict]:
    """Build a line from exactly one population anchor pair (AI_FIRST_TURN_POPULATION_POINT_COUNT anchors on turn one)."""
    preset_name = getattr(game_map, 'map_preset_name', None)
    if preset is None and preset_name:
        try:
            from map_preset_loader import load_map_preset
            preset = load_map_preset(preset_name)
        except Exception:
            preset = None
    if preset and hasattr(preset, 'get_road_segment_points_for_ai'):
        return _try_build_osm_line_from_population_pairs(
            ops, player, game_map, spendable, current_year,
            points_with_pop=points_with_pop, rng=rng,
            existing_routes=existing_routes, preset=preset, relaxed=relaxed,
        )
    candidates = _ai_first_turn_population_points(ops, player, game_map, min_pop=_ai_min_population(ops))
    picked = _ai_first_turn_pick_point_pair(candidates, rng, current_year)
    if not picked:
        return None
    p1, p2, _, _ = picked
    is_first = _is_first_line_for_player(ops, player, game_map)
    min_line_length = max(
        MIN_FIRST_LINE_LENGTH_GRID if is_first else MIN_LINE_LENGTH_GRID,
        AI_LOCAL_STOP_SPACING_GRID,
    )
    return _try_create_line_from_endpoint_pair(
        ops, player, game_map, p1, p2, spendable, current_year,
        preset_name, preset, rng, min_line_length, existing_routes=existing_routes,
    )


def _try_force_first_turn_line_build(
    ops,
    player,
    game_map,
    current_year: int,
    rng: random.Random,
    preset,
    *,
    existing_routes=None,
    points_with_pop=None,
) -> Optional[dict]:
    """Queue a first-turn line from one population anchor pair."""
    if not _ai_needs_first_turn_line(
        ops, player,
        first_calendar_year=_is_first_game_year(ops, current_year),
        ai_join_first_line_pending=_ai_join_year_pending_first_line(ops, player, current_year),
    ):
        return None
    from game_presets import AI_FIRST_LINE_MAX_MONEY_SHARE
    money = max(0, int(ops.get_player_money(player) * AI_FIRST_LINE_MAX_MONEY_SHARE))
    force_cap = _ai_budget_bounds(
        ops, current_year, money,
        ceiling=(120000 if _ai_map_uses_street_build(game_map, preset) else 20000),
    )

    def build():
        return _try_ai_two_point_line_build(
            ops, player, game_map, force_cap, current_year, rng, preset,
            existing_routes=existing_routes, points_with_pop=points_with_pop, relaxed=True,
        )
    return _ai_open_with_a_paying_line(ops, player, game_map, build)


def _try_mandatory_extend_completed_lines(
    ops,
    player,
    game_map,
    current_year: int,
    spendable: int,
    min_extend_spendable: int,
    route_extend_ok: bool,
    extension_profit_gate: bool,
    points_with_pop: list,
    rng: random.Random,
    preset,
    lines_requiring_extension_for_station: list,
    *,
    line_build_complete: bool,
) -> Optional[tuple]:
    """Extend finished lines once initial construction is complete."""
    if not line_build_complete or not route_extend_ok or spendable <= min_extend_spendable:
        return None
    if not player.get_line_names():
        return None
    if lines_requiring_extension_for_station:
        extend_result = _try_extend_line(
            ops, player, game_map, spendable, current_year, points_with_pop,
            rng=rng, preset=preset, line_names_priority=lines_requiring_extension_for_station,
            require_profit_when_troubled=False,
        )
        if extend_result:
            return ('extend_line', extend_result)
    extend_result = _try_extend_line(
        ops, player, game_map, spendable, current_year, points_with_pop,
        rng=rng, preset=preset, require_profit_when_troubled=extension_profit_gate,
    )
    if extend_result:
        return ('extend_line', extend_result)
    return None


# Max population points to consider for AI line building.
# Raising this helps AIs consistently find higher-pop endpoints early.
_MAX_BUILD_CANDIDATES = 14
# Year-1 OSM openers: each AI samples this many population anchors and routes the best pairs of them.
AI_FIRST_TURN_POPULATION_POINT_COUNT = 10
# Of the random population anchors an AI pairs into routes, at least this share (4 of 6)
# come from the map's most populous cells (the top AI_TOP_POPULATION_FRACTION of them).
AI_TOP_POPULATION_ANCHOR_SHARE = 4 / 6
AI_TOP_POPULATION_FRACTION = 0.05
# OSM pair-first builder: random population anchors, fewer street-route attempts per turn.
_MAX_OSM_BUILD_CANDIDATES = 20


def _ai_line_creation_randomness_factor(ops) -> float:
    """Game-wide multiplier for AI route anchor sampling and stochastic build attempts."""
    from game_presets import AI_LINE_CREATION_RANDOMNESS_FACTOR

    game = ops.get_game() if ops else None
    raw = getattr(game, 'ai_line_creation_randomness_factor', None) if game is not None else None
    factor = float(AI_LINE_CREATION_RANDOMNESS_FACTOR if raw is None else raw)
    return max(1.0, min(3.0, factor))


def _ai_route_candidate_count(ops) -> int:
    """Random population anchors sampled when scoring OSM route pairs (game setting)."""
    from game_presets import AI_ROUTE_CANDIDATE_COUNT_DEFAULT

    game = ops.get_game() if ops else None
    base = int(
        getattr(game, 'ai_route_candidate_count', AI_ROUTE_CANDIDATE_COUNT_DEFAULT)
        if game is not None else AI_ROUTE_CANDIDATE_COUNT_DEFAULT
    )
    scaled = int(round(base * _ai_line_creation_randomness_factor(ops)))
    return max(2, min(scaled, _MAX_OSM_BUILD_CANDIDATES))
_MAX_OSM_PAIR_ROUTE_ATTEMPTS = 8
_MAX_FIRST_TURN_OSM_PAIR_ROUTE_ATTEMPTS = 6
_OSM_ROAD_UNIT_COST = 225
# Max population points for extend-line scoring (fewer = faster)
_MAX_EXTEND_POINTS = 8
# Max candidates to call calculate_extend_cost per line (expensive on large maps)
_MAX_EXTEND_COST_CALLS = 4
# Max lines to consider for extend (fewer = faster; 2 is enough for variety)
_MAX_EXTEND_LINES = 4
# Max population points for station placement
_MAX_STATION_POINTS = 8
# Minimum stations required for a line to generate profit (0 or 1 = no profit)
MIN_STATIONS_FOR_PROFIT = 2
# AI line names: only use a geographic label (e.g. street) if it lies within this distance of the route sample point.
from game_presets import AI_LINE_NAME_MAX_DISTANCE_M, AI_LINE_NAME_MIN_ROUTE_FRACTION
# When extending onto a different street, max distance from line end to that street (grid units ≈ km).
AI_BUS_NEIGHBOR_STREET_MAX_GAP_M = 5.0
AI_RAIL_NEIGHBOR_STREET_MAX_GAP_M = 100.0
AI_BUS_NEIGHBOR_STREET_MAX_GAP_GRID = AI_BUS_NEIGHBOR_STREET_MAX_GAP_M / 1000.0
AI_RAIL_NEIGHBOR_STREET_MAX_GAP_GRID = AI_RAIL_NEIGHBOR_STREET_MAX_GAP_M / 1000.0


def _route_polyline_length(route: list) -> float:
    """Total length of route polyline in grid units."""
    if not route or len(route) < 2:
        return 0.0

    def _pt(p):
        if isinstance(p, (list, tuple)) and len(p) >= 2:
            return (float(p[0]), float(p[1]))
        return (float(getattr(p, 'x', 0)), float(getattr(p, 'y', 0)))

    t = 0.0
    for i in range(len(route) - 1):
        a, b = _pt(route[i]), _pt(route[i + 1])
        t += math.hypot(b[0] - a[0], b[1] - a[1])
    return t


def _ai_chord_length_grid(p1, p2) -> float:
    return math.hypot(float(p2[0]) - float(p1[0]), float(p2[1]) - float(p1[1]))


def _ai_is_allowed_straight_land_segment(
    p1, p2, game_map, preset_name: str, current_year: int,
) -> bool:
    """Straight land segments are only allowed as short connectors or over water."""
    if _ai_route_segment_is_water_crossing(
        game_map, preset_name or '',
        float(p1[0]), float(p1[1]), float(p2[0]), float(p2[1]),
    ):
        return True
    try:
        from map_preset_loader import preset_has_road_support
        if not preset_name or not preset_has_road_support(preset_name):
            return True
    except Exception:
        return True
    return _ai_chord_length_grid(p1, p2) <= float(AI_MAX_STRAIGHT_LAND_SEGMENT_GRID)


def _ai_snap_route_endpoints_to_anchors(route_points, anchor_a, anchor_b) -> Optional[list]:
    """Orient route to population anchors; keep street-snapped endpoints when already near anchors."""
    if not route_points or len(route_points) < 2:
        return None
    if not _ai_route_endpoints_match_pop_anchors(route_points, anchor_a, anchor_b):
        return None
    out = list(route_points)
    if (
        _ai_point_near_population_anchor(out[0], anchor_b)
        and _ai_point_near_population_anchor(out[-1], anchor_a)
    ):
        out = list(reversed(out))
    return _ai_round_route_points(out)


_AI_STREET_ROUTE_CACHE: dict = {}
_AI_STREET_ROUTE_CACHE_MAX = 512


def _ai_street_route_cache_key(p1, p2, preset_name: str, current_year: int, osm_pair_route: bool) -> tuple:
    return (
        preset_name or '',
        int(current_year),
        bool(osm_pair_route),
        round(float(p1[0]), 2),
        round(float(p1[1]), 2),
        round(float(p2[0]), 2),
        round(float(p2[1]), 2),
    )


def _ai_route_between_points(
    p1, p2, game_map, preset_name: str, current_year: int, *, finalize: bool = True,
    osm_pair_route: bool = False, mandatory_opener: bool = False, avoid_route: list = None,
    allow_water: bool = True, avoid_lines: list = None,
) -> Optional[list]:
    """Route between two points for an AI land line (``allow_water`` False for buses: by bridges only;
    ``avoid_lines``: routes of lines whose streets it keeps off where it can).

    Presets with OSM road data: graph route along street polylines (connectors up to 10 m,
    water crossings as straight chords between shore streets); never a straight land chord.
    Other maps: a straight segment when allowed.
    """
    p1t = (float(p1[0]), float(p1[1]))
    p2t = (float(p2[0]), float(p2[1]))
    preset_name = preset_name or getattr(game_map, 'map_preset_name', '') or ''

    from map_preset_loader import preset_has_road_support
    if not (preset_name and preset_has_road_support(preset_name)):
        if osm_pair_route:
            return None
        if _ai_is_allowed_straight_land_segment(p1t, p2t, game_map, preset_name, current_year):
            return [p1t, p2t]
        return None

    cache_key = _ai_street_route_cache_key(p1t, p2t, preset_name, current_year, True) + (bool(allow_water),)
    if avoid_lines:   # (only the lines near the route matter)
        reach = 0.5 + math.dist(p1t, p2t) / 2
        mid = ((p1t[0] + p2t[0]) / 2, (p1t[1] + p2t[1]) / 2)
        avoid_lines = [r for r in avoid_lines if any(math.dist(mid, (float(p[0]), float(p[1]))) <= 1.5 * reach for p in r)]
        cache_key = cache_key + ('avoid', hash(tuple(tuple(_ai_round_grid_point(p) for p in r) for r in avoid_lines)))
    if avoid_route:
        cache_key = cache_key + (len(avoid_route), tuple(_ai_round_grid_point(p) for p in (avoid_route[0], avoid_route[-1])))
    if cache_key in _AI_STREET_ROUTE_CACHE:
        cached = _AI_STREET_ROUTE_CACHE[cache_key]
        return list(cached) if cached else None

    pts = None
    if _ai_osm_street_routing_data_available(game_map, preset_name):
        try:
            from ai_street_router import find_ai_street_route
            snap = AI_POPULATION_ANCHOR_RADIUS_GRID if osm_pair_route else 1.5
            raw = find_ai_street_route(
                game_map, p1t[0], p1t[1], p2t[0], p2t[1], int(current_year), max_snap_grid=snap,
                avoid_route=avoid_route, allow_water_crossing=allow_water, avoid_lines=avoid_lines,
                # Extensions start exactly at the line end (it is already on a street).
                start_snap_grid=0.009 if avoid_route else None,
            )
            pts = _ai_round_route_points(raw) if raw and len(raw) >= 2 else None
        except Exception:
            pts = None
    if pts is not None and not _ai_osm_route_passes_build_rules(
        game_map, pts, current_year, preset_name, is_bus_line=not allow_water,
    ):
        pts = None
    _AI_STREET_ROUTE_CACHE[cache_key] = list(pts) if pts else None
    if len(_AI_STREET_ROUTE_CACHE) > _AI_STREET_ROUTE_CACHE_MAX:
        _AI_STREET_ROUTE_CACHE.clear()
    return pts


def _ai_route_toward_anchor(
    p1, p2, game_map, current_year: int, min_len: float, max_len: float,
) -> Optional[list]:
    """Street route that starts at p1 and heads toward p2 (see find_ai_street_route_toward)."""
    try:
        from ai_street_router import find_ai_street_route_toward
        raw = find_ai_street_route_toward(
            game_map, float(p1[0]), float(p1[1]), float(p2[0]), float(p2[1]), int(current_year),
            float(min_len), float(max_len), max_snap_grid=AI_POPULATION_ANCHOR_RADIUS_GRID,
            accept=lambda x, y: _ai_population_near_point(game_map, x, y) > 0,
        )
    except Exception:
        return None
    pts = _ai_round_route_points(raw) if raw else None
    if not pts or len(pts) < 2:
        return None
    if not _ai_osm_route_passes_build_rules(game_map, pts, current_year, is_bus_line=False):
        return None
    return pts


def _try_create_line_from_endpoint_pair(
    ops,
    player,
    game_map,
    p1,
    p2,
    spendable: int,
    current_year: int,
    preset_name: str,
    preset,
    rng,
    min_line_length: float,
    existing_routes: list = None,
) -> Optional[dict]:
    """Queue a line between two endpoints using street polylines (not long land chords)."""
    if _ai_turn_build_mode(ops, current_year) == 'ferry':
        return None  # ferry companies build ferries only
    from ai_specialties import first_line_length_bounds
    spec_min, spec_max = _ai_turn_length_bounds(game_map, current_year)
    if not (player.get_line_names() or []):
        # A company's first line keeps to its specialty's first-line lengths (commuter rail: a
        # short line that opens soon), as on the street maps.
        first_min, first_max = first_line_length_bounds(_AI_TURN_SPECIALTY, game_map)
        if first_max is not None:
            spec_max = float(first_max) if spec_max is None else min(float(spec_max), float(first_max))
        if first_min is not None:
            spec_min = float(first_min) if spec_min is None else min(float(spec_min), float(first_min))
    if spec_min is not None:
        min_line_length = max(min_line_length, float(spec_min))  # the line must fit the specialty
    dist_chord = _ai_chord_length_grid(p1, p2)
    if dist_chord < min_line_length or (spec_max is not None and dist_chord > float(spec_max)):
        return None
    if _ai_population_near_point(game_map, p1[0], p1[1]) <= 0 or _ai_population_near_point(game_map, p2[0], p2[1]) <= 0:
        return None
    if existing_routes and _segment_overlaps_existing_routes(p1, p2, existing_routes, game_map=game_map):
        return None
    points = _ai_route_between_points(p1, p2, game_map, preset_name or '', current_year)
    if not points or len(points) < 2:
        return None
    dist = _route_polyline_length(points)
    use_bus = _ai_turn_build_mode(ops, current_year) == 'bus'
    elev = _get_safe_elevation_levels(points, game_map, preset_name or '', base='street', year=int(ops.get_year()))
    # The price the game will charge (its own quote, less the company's difficulty discount):
    # a flat per-mile guess here once let a line cost twice the budget.
    try:
        quote = int(ops.calculate_line_cost(points, elev, is_bus_line=use_bus)['cost'])
        cost = max(15, int(ops.get_effective_cost_for_player(player, quote)))
    except Exception:
        return None
    if cost > spendable:
        return None
    if not _ai_planned_route_endpoints_have_station_sites(
        ops, player, game_map, points, is_bus_hint=use_bus,
    ):
        return None
    if not _ai_can_afford_line_with_two_stations(ops, player, cost):
        return None
    cost_info = {'cost': cost, 'length': dist, 'points_count': len(points), 'elevation_levels': elev}
    line_name = _generate_ai_line_name(
        player, rng, ops=ops, route_points=points, current_year=current_year,
    )
    snapshot = _ai_build_snapshot(ops, player)
    try:
        result = _ai_submit_build(ops, player, 'create_line', name=line_name, points=points,
            elevation_levels=elev,
            is_ferry_line=False, is_bus_line=use_bus,
        )
    except Exception:
        _ai_withdraw_new_builds(ops, player, snapshot)
        return None
    if not result.get('success', True):
        return None
    result['line_name'] = line_name
    result['points'] = points
    result['cost'] = cost
    service = _decide_ai_bus_service_type(points) if use_bus else _decide_ai_rail_service_type(points)
    _ai_record_line_service_type(ops, line_name, service)
    if not _ai_open_line_with_two_stations(
        ops, player, line_name, points, is_bus_line=use_bus, service_type=service,
    ):
        _ai_withdraw_new_builds(ops, player, snapshot)
        return None
    if use_bus:
        _try_assign_unassigned_bus_to_line(ops, player, line_name)
    return result


def _line_needs_extension_before_second_station(ops, line_name: str, line) -> bool:
    """True if the line cannot place a second station at required spacing along the current route length."""
    if not line or not line_name:
        return False
    stations = line.get_stations() if hasattr(line, 'get_stations') else []
    if len(stations) >= 2:
        return False
    route = (
        ops.get_line_route_including_extensions(line_name)
        if hasattr(ops, 'get_line_route_including_extensions')
        else (line.get_route() if hasattr(line, 'get_route') else [])
    )
    if not route or len(route) < 2:
        return True
    min_sp = _get_ai_station_spacing(line_name=line_name, line=line)
    return _route_polyline_length(route) < min_sp


def _ai_min_spacing_for_new_route(
    route: list,
    *,
    is_bus: bool = False,
    service_type: str = None,
) -> float:
    """Minimum route length so two AI stations can be placed at required spacing."""
    if service_type:
        spacing = _ai_spacing_for_service(service_type, is_bus=is_bus)
        if spacing is not None:
            return spacing
    if is_bus:
        return AI_BUS_STOP_SPACING_GRID
    if route and len(route) >= 2:
        inferred = _decide_ai_rail_service_type(route)
        spacing = _ai_spacing_for_service(inferred, is_bus=False)
        if spacing is not None:
            return spacing
    return max(MIN_STATION_SPACING_GRID, AI_LOCAL_STOP_SPACING_GRID)


def _ai_extend_route_with_straight_connector(route: list, extra_len: float, from_end: bool) -> Optional[list]:
    """Add a straight segment; length cannot exceed the adjoining on-street segment."""
    if not route or len(route) < 2 or extra_len <= 0:
        return None
    max_len = float(AI_MAX_STRAIGHT_LAND_SEGMENT_GRID)
    extra_len = float(extra_len)
    pts = [(float(p[0]), float(p[1])) for p in route]
    if from_end:
        ax, ay = pts[-2]
        bx, by = pts[-1]
    else:
        ax, ay = pts[1]
        bx, by = pts[0]
    seg_len = math.hypot(bx - ax, by - ay)
    if seg_len < 1e-9:
        return None
    extra_len = min(extra_len, seg_len, max_len)
    if extra_len <= 0:
        return None
    ux, uy = (bx - ax) / seg_len, (by - ay) / seg_len
    if from_end:
        new_pt = (bx + ux * extra_len, by + uy * extra_len)
        return pts + [new_pt]
    new_pt = (bx - ux * extra_len, by - uy * extra_len)
    return [new_pt] + pts


def _ai_ensure_route_supports_two_stations(
    route: list,
    game_map,
    preset_name: str,
    current_year: int,
    preset=None,
    *,
    is_bus: bool = False,
    service_type: str = None,
    ops=None,
    mandatory_opener: bool = False,
) -> Optional[list]:
    """Lengthen a route when it is too short for two stations at required spacing."""
    if not route or len(route) < 2:
        return None
    pts = [(float(p[0]), float(p[1])) for p in route]
    min_sp = _ai_min_spacing_for_new_route(pts, is_bus=is_bus, service_type=service_type)
    if _route_polyline_length(pts) >= min_sp:
        return pts
    if mandatory_opener:
        return pts if _route_polyline_length(pts) >= MIN_LINE_LENGTH_GRID else None

    if preset_name and (ops is None or not _ai_turn_time_low(ops, 40.0)):
        try:
            from map_preset_loader import get_preset_road_extension_points
            start, end = pts[0], pts[-1]
            max_gap = (
                AI_BUS_NEIGHBOR_STREET_MAX_GAP_GRID if is_bus else AI_RAIL_NEIGHBOR_STREET_MAX_GAP_GRID
            )
            for extend_from_end in (True, False):
                base = end if extend_from_end else start
                other = start if extend_from_end else end
                road_pts = get_preset_road_extension_points(
                    preset_name,
                    game_map,
                    base,
                    other,
                    current_year,
                    extend_from_end,
                    max_points=12,
                    prefer_bridges=True,
                    preset=preset,
                    max_neighbor_street_gap_grid=max_gap,
                )
                if len(road_pts) < 2:
                    continue
                if extend_from_end:
                    extended = pts + [(float(p[0]), float(p[1])) for p in road_pts[1:]]
                else:
                    extended = [(float(p[0]), float(p[1])) for p in road_pts[:-1]] + pts
                finalized = _ai_finalize_osm_route_points(
                    extended, game_map, preset_name, current_year, min_sp,
                )
                if finalized and _route_polyline_length(finalized) >= min_sp:
                    return finalized
        except Exception:
            pass

    need = min_sp - _route_polyline_length(pts) + 0.05
    max_connector = float(AI_MAX_STRAIGHT_LAND_SEGMENT_GRID)
    if need > max_connector:
        return None
    from operations import _ai_land_straight_limit_applies, _ai_route_has_overlong_land_straight_segment

    for from_end in (True, False):
        candidate = _ai_extend_route_with_straight_connector(pts, need, from_end)
        if not candidate:
            continue
        if preset_name:
            base = pts[-1] if from_end else pts[0]
            tip = candidate[-1] if from_end else candidate[0]
            street_span = _ai_route_between_points(
                base, tip, game_map, preset_name, current_year, finalize=False,
            )
            if street_span and len(street_span) >= 2:
                span_len = _route_polyline_length(street_span)
                if span_len + 0.05 >= need:
                    if from_end:
                        candidate = pts + [(float(p[0]), float(p[1])) for p in street_span[1:]]
                    else:
                        candidate = [(float(p[0]), float(p[1])) for p in street_span[:-1]] + pts
        if _ai_land_straight_limit_applies(game_map) and _ai_route_has_overlong_land_straight_segment(
            game_map, candidate, skip_osm=True, current_year=int(current_year),
        ):
            continue
        if _route_polyline_length(candidate) >= min_sp:
            return candidate
    return None


def _ai_resolve_unique_station_name(
    ops,
    player,
    base_name: str,
    x: float = None,
    y: float = None,
    line_name: str = None,
) -> str:
    """Return a station name unique for this player (built + queued).

    Reuses base_name when it matches a transfer hub within AI_STATION_TRANSFER_NAME_MAX_DISTANCE_M
    of a stop on another line."""
    base = (base_name or "Station").strip()
    if (
        x is not None
        and y is not None
        and line_name
        and hasattr(ops, "station_transfer_name_reuse_allowed")
    ):
        try:
            if ops.station_transfer_name_reuse_allowed(
                player, base, float(x), float(y), [line_name],
            ):
                return base
        except Exception:
            pass
    for try_name in _ai_station_name_alternatives(base):
        if hasattr(ops, 'assert_station_name_unique_for_player'):
            try:
                kwargs = {}
                if x is not None and y is not None and line_name:
                    kwargs = {
                        "x": float(x),
                        "y": float(y),
                        "line_names": [line_name],
                    }
                ops.assert_station_name_unique_for_player(player, try_name, **kwargs)
                return try_name
            except ValueError:
                continue
        elif try_name:
            return try_name
    try:
        from game_presets import MAJOR_TERMINAL_STATION_NAMES
        for alt in MAJOR_TERMINAL_STATION_NAMES:
            if alt == base:
                continue
            if hasattr(ops, 'assert_station_name_unique_for_player'):
                try:
                    kwargs = {}
                    if x is not None and y is not None and line_name:
                        kwargs = {"x": float(x), "y": float(y), "line_names": [line_name]}
                    ops.assert_station_name_unique_for_player(player, alt, **kwargs)
                    return alt
                except ValueError:
                    continue
    except Exception:
        pass
    for fallback in ("Transfer Point", "Transit Stop", "Platform", "Depot", "Waypoint"):
        if fallback != base:
            if hasattr(ops, 'assert_station_name_unique_for_player'):
                try:
                    ops.assert_station_name_unique_for_player(player, fallback)
                    return fallback
                except ValueError:
                    continue
            return fallback
    return base


def _adjust_ai_fares(
    ops,
    player,
    current_year: int,
    game_map,
    rng: random.Random = None,
    *,
    line_names: list = None,
) -> list:
    """Set every line's fare to the one that should bring in the most (_ai_best_fare), at once.
    Returns the names of the lines whose fare changed."""
    del current_year, rng
    map_lines = game_map.get_lines_by_name() or {}
    updated = []
    for line_name in (line_names if line_names is not None else player.get_line_names()):
        line = map_lines.get(line_name)
        if line is None or not hasattr(line, 'fare') or len(line.get_stations() or []) < 2:
            continue
        fare = _ai_best_fare(ops, line)
        if fare is None or fare == ops.get_line_fare(line):
            continue
        try:
            ops.submit_move(player, 'set_fare', line=line, fare=fare)
            updated.append(line_name)
        except Exception:
            pass
    return updated


def _ai_quality_earning_factor(quality: float) -> float:
    """What a line of this quality takes in fares, relative to others: better lines keep more of
    their riders (as in ridership_matrix) and may charge each of them more."""
    from game_presets import quality_fare_multiplier
    q = min(3.0, max(1.0, float(quality)))
    return min(1.0, 0.5 + (q - 1.0) * 0.15) * quality_fare_multiplier(q)


# The most a fleet of n vehicles is taken to earn next to one, as a multiple of n (riders who
# would not wait for a rare vehicle come when it runs often).
AI_FLEET_MOST_GAIN = 5.0


def _ai_planned_fleets(ops, player, build_cost: float, is_bus: bool) -> list:
    """[(vehicles, yearly share of the extra ones' price)] an AI company may count on for a planned
    line besides judging it with one: AI_PLANNED_FLEETS when it made money last year (or is rich
    enough not to mind: _ai_loss_is_small; or is stuck on a line that will not pay, or borrowing), and always for
    horse-drawn coaches (cheap to buy, and one alone comes too seldom to be of use), as far as it could pay for them after building,
    keeping its reserve."""
    from game_presets import AI_EARLY_EXPANSION_RESERVE, AI_HORSE_BUS_LAST_YEAR, AI_OPENING_FLEETS, AI_PLANNED_FLEETS
    invest = player is not None and _ai_must_invest(ops, player)
    if (player is None or not getattr(player, 'is_ai', False)
            or (float(getattr(player, 'last_year_net', 0) or 0) <= 0 and not _ai_loss_is_small(ops, player)
                and not _ai_stagnating(ops, player) and not _AI_BUILD_CREDIT and not invest
                and not (is_bus and int(ops.get_year()) <= AI_HORSE_BUS_LAST_YEAR))):
        return []
    line = ops._running_line_of_kind(player, is_bus) or ops._running_line_of_kind(player, not is_bus)
    vehicle = ops.planned_street_car(player, is_bus) or (line.vehicles[0] if line is not None else None)
    if vehicle is None and invest:   # (it runs none yet: the one it owns)
        vehicle = next(iter((getattr(player, 'buses', None) if is_bus else player.get_trainsets()) or []), None)
    if vehicle is None:
        return []
    try:
        price = float(ops.get_effective_marketplace_price_for_player(
            player, vehicle.get_price(int(ops.get_year()))))
    except Exception:
        return []
    left = (float(ops.get_player_money(player)) - float(build_cost)
            - float(ops.inflate_economic_value(AI_EARLY_EXPANSION_RESERVE, max_factor=10.0)))
    if _AI_BUILD_CREDIT:   # (a line on credit: the loan buys them, _ai_borrow_for_build)
        left = max(left, float(_AI_BUILD_CREDIT) / 2 - float(build_cost))
    held = 0.0
    if invest:   # (the money must also last until enough people ride)
        from game_presets import AI_LINE_EXPECTED_SERVICE_HOURS, AI_OPENING_FLEET_YEARS_HELD
        held = (AI_OPENING_FLEET_YEARS_HELD * float(AI_LINE_EXPECTED_SERVICE_HOURS)
                * float(ops.get_schedule_operating_cost_per_train_hour(int(ops.get_year()), line)))
    return [(n, price * (n - 1) / AI_SERVICE_TRIAL_PAYBACK_YEARS)
            for n in (AI_OPENING_FLEETS if invest and not is_bus else AI_PLANNED_FLEETS)
            if price * (n - 1) + held * n <= left]


def _ai_line_speed(ops, line) -> Optional[float]:
    """Average speed (mph) riders travel at on a line, a bus in its traffic; None without vehicles."""
    return ops.line_ride_speed(line)


def _ai_experience_factor(ops, is_bus: bool) -> float:
    """What running lines of this kind (every company's: their results are public) earned last year
    next to what the estimate for planned lines would have said of them; 1 while none has run a full
    year. Worked out once a year (AI_EXPERIENCE_*)."""
    from game_presets import AI_EXPERIENCE_LIMITS, AI_EXPERIENCE_LINES, AI_EXPERIENCE_MARGIN
    import ridership_matrix
    year = int(ops.get_year())
    known = ops.__dict__.get('_ai_experience')
    if known is None or known[0] != year:
        known = ops._ai_experience = (year, {})
    if bool(is_bus) in known[1]:
        return known[1][bool(is_bus)]
    lines = ops.get_map_lines() or {}
    ran = []
    for player in ops.get_players():
        report = getattr(player, 'last_earnings_report', None) or {}
        for entry in report.get('lines') or []:
            line = lines.get(entry['name'])
            if (line is not None and not _line_is_ferry(line) and _line_is_bus(line) == bool(is_bus)
                    and entry['fares'] > 0 and line.vehicles and len(line.get_stations() or []) >= 2
                    and len(ops.line_service_parts(line)) <= 1):
                ran.append((entry['fares'], line))
    # (some of the best, the middling and the worst)
    ran.sort(key=lambda item: -item[0])
    if len(ran) > AI_EXPERIENCE_LINES:
        ran = [ran[round(i * (len(ran) - 1) / (AI_EXPERIENCE_LINES - 1))] for i in range(AI_EXPERIENCE_LINES)]
    ratios = []
    for fares, line in ran:
        try:
            fare = ops.planned_line_fare(year, line.route_length_miles(), _ai_line_speed(ops, line),
                                         stops=line.stops_on_the_way(), pace=line.running_pace())
            riders = ridership_matrix.estimate_planned_route_riders(
                ops, [tuple(p[:2]) for p in line.get_route()], year, fare=fare, vehicles=len(line.vehicles),
                speed_mph=_ai_line_speed(ops, line), pace=line.running_pace(), stops=[(float(st.get_x()), float(st.get_y())) for st in ops.line_stations_in_order(line)],
                exclude_lines=(line.get_name(),), quality=_ai_planned_quality(is_bus))
            expected = riders * fare * _ai_planned_quality_factor(is_bus)
            if expected > 0:
                ratios.append(fares / expected)
        except Exception:
            continue
    ratios.sort()
    low, high = AI_EXPERIENCE_LIMITS
    factor = max(low, min(high, ratios[round(0.35 * (len(ratios) - 1))] * AI_EXPERIENCE_MARGIN)) if ratios else 1.0
    known[1][bool(is_bus)] = factor
    return factor


def _ai_planned_quality(is_bus: bool = False) -> float:
    """The quality a planned line will have with the maintenance workers the company will hire for
    it (AI_PLANNED_MAINTENANCE_WORKERS)."""
    from game_presets import (AI_PLANNED_MAINTENANCE_WORKERS, BUS_LINE_BASE_QUALITY, TRAIN_LINE_BASE_QUALITY,
                              maintenance_quality_gain)
    base = BUS_LINE_BASE_QUALITY if is_bus else TRAIN_LINE_BASE_QUALITY
    return base + maintenance_quality_gain(AI_PLANNED_MAINTENANCE_WORKERS)


def _ai_planned_quality_factor(is_bus: bool = False) -> float:
    """How much more a planned line should take in fares at that quality than at quality 1 (besides
    the shorter felt ride, which the riders estimate counts)."""
    return _ai_quality_earning_factor(_ai_planned_quality(is_bus)) / _ai_quality_earning_factor(1.0)


def _ai_hire_maintenance_workers(ops, player) -> int:
    """Hire maintenance workers and put each on the line where its better quality should bring in
    the most extra fares, while that repays the hiring price within AI_MAINTENANCE_PAYBACK_YEARS;
    then set the fares again, as riders accept more on a better line. Returns how many were hired."""
    from game_presets import AI_MAINTENANCE_CASH_RESERVE, AI_MAINTENANCE_PAYBACK_YEARS, maintenance_quality_gain
    from worker import MAINTENANCE_WORKER
    year = int(ops.get_year())
    lines = ops.get_map_lines() or {}
    history = ops._year_end_history()
    earned = (history[max(history)].get('profit') or {}) if history else {}
    fares, other_quality = {}, {}
    for name in player.get_line_names() or []:
        line = lines.get(name)
        if line is None or not getattr(line, 'vehicles', None) or len(line.get_stations() or []) < 2:
            continue
        income = float(earned.get(name, 0) or 0)
        if name not in earned or _ai_must_invest(ops, player):
            # (its first years: what it is planned to earn; badly kept it would never get the riders)
            try:
                income = max(income, _ai_planned_line_fares(ops, player, line, len(line.vehicles), 1))
            except Exception:
                pass
        if income <= 0:
            continue
        line.update_quality()
        workers = line.workers_at_stations()
        other_quality[name] = float(line.quality) - maintenance_quality_gain(workers)
        fares[name] = income / _ai_quality_earning_factor(line.quality)
    if not fares:
        ops.auto_assign_maintenance_workers(player)
        return 0

    plan = dict.fromkeys(fares, 0)

    shares = ops.maintenance_hub_shares(player)    # (a line's workers also serve the lines at its hubs)

    def gain(name):
        """Extra fares a year from one more worker on the line, for it and the lines it shares hubs with."""
        total = 0.0
        for other in plan:
            each = 1.0 if other == name else shares.get(other, {}).get(name, 0.0)
            if each > 0:
                there = plan[other] + sum(share * plan.get(b, 0) for b, share in shares.get(other, {}).items())
                now, more = (_ai_quality_earning_factor(other_quality[other] + maintenance_quality_gain(there + k))
                             for k in (0.0, each))
                total += fares[other] * (more - now)
        return total

    have = ops.player_maintenance_workers_rented(player)
    for _ in range(have):
        plan[max(plan, key=gain)] += 1
    supply = _ai_workers_to_hire(ops, player, MAINTENANCE_WORKER)
    if ops.player_has_active_worker_strike(player):
        supply = 0
    cash = float(player.get_money()) - _inflate_econ(ops, year, AI_MAINTENANCE_CASH_RESERVE)
    hire = 0
    while hire < supply:
        name = max(plan, key=gain)
        cost = ops.calculate_worker_rental_cost(MAINTENANCE_WORKER, hire + 1, year)
        each = cost / (hire + 1)
        if cost > cash or gain(name) * AI_MAINTENANCE_PAYBACK_YEARS < each:
            break
        plan[name] += 1
        hire += 1
    if hire:
        try:
            ops.submit_move(player, 'rent_workers', worker_type=MAINTENANCE_WORKER, quantity=hire)
        except ValueError:
            hire = 0
            plan = {}
    if not plan:
        ops.auto_assign_maintenance_workers(player)
        return 0
    changed = [n for n in player.get_line_names() or [] if n in lines
               and int(getattr(lines[n], 'maintenance_workers', 0) or 0) != plan.get(n, 0)]
    # (lines losing workers first: only free ones can be assigned)
    for name in sorted(changed, key=lambda n: plan.get(n, 0) - int(getattr(lines[n], 'maintenance_workers', 0) or 0)):
        ops.submit_move(player, 'set_line_maintenance_workers', line_name=name, count=plan.get(name, 0))
    if changed:
        _adjust_ai_fares(ops, player, year, ops.get_map(), line_names=[n for n in changed if n in plan])
    return hire


def _try_prevent_worker_strikes(ops, player, current_year: int) -> Optional[dict]:
    """Raise the company's pay for each hired worker type to at least the least its workers
    accept (worker protection laws raise it), so a strike warning never turns into a strike."""
    if not hasattr(player, 'get_worker_rental') or not hasattr(ops, 'set_worker_salary_multiplier'):
        return None
    from worker import CONSTRUCTION_WORKER, ENGINEER, LAWYER, MAINTENANCE_WORKER

    adjustments = []
    for wt in (ENGINEER, CONSTRUCTION_WORKER, MAINTENANCE_WORKER, LAWYER):
        rental = player.get_worker_rental(wt.name)
        if not rental or int(getattr(rental, 'quantity', 0) or 0) <= 0:
            continue
        current = float(rental.get_salary_multiplier())
        demand = float(getattr(rental, 'demanded_multiplier', 1.0) or 1.0)
        if hasattr(player, 'get_worker_pay_floor'):
            demand = max(demand, player.get_worker_pay_floor())
        safe_pay = min(5.0, demand)
        if safe_pay > current + 1e-6:
            try:
                ops.submit_move(player, 'set_worker_pay', worker_type_name=wt.name, multiplier=safe_pay)
                adjustments.append({'worker': wt.name, 'from': current, 'to': safe_pay})
            except Exception:
                pass
    if adjustments:
        return {'adjustments': adjustments}
    return None


def _ai_apply_worker_strike_prevention(ops, player, current_year: int, record_action) -> None:
    """Always try to lift salaries for hired worker types before strikes begin."""
    while True:
        strike_guard = _try_prevent_worker_strikes(ops, player, current_year)
        if not strike_guard:
            break
        record_action('adjust_worker_salary', strike_guard)


def _adjust_ai_schedules(
    ops,
    player,
    game_map,
    *,
    has_profitable_line: bool,
    is_losing_money: bool,
    is_wealthy_and_profitable: bool,
    early_growth: bool,
    schedule_survival_tight: bool = False,
    line_names: list = None,
    force_line_names: set = None,
) -> list:
    """Set peak/off_peak/night schedules as high as physics allows without net schedule loss.

    Uses ``compute_max_affordable_ai_schedule``: gross line profit must cover AI-budgeted
    schedule operating cost (8× nominal cost per train run × trips per year × trainsets)."""
    map_lines = game_map.get_lines_by_name() or {}
    updated = []
    force_line_names = force_line_names or set()
    names = line_names if line_names is not None else player.get_line_names()
    current_year = ops.get_year() if ops and hasattr(ops, 'get_year') else 1830
    for line_name in names:
        line = map_lines.get(line_name)
        if not line or not hasattr(line, 'schedule') or not hasattr(line, 'set_schedule_frequency'):
            continue
        if _line_complete_station_count(line) < 2:
            continue
        if not hasattr(line, 'get_max_frequency_per_hour'):
            continue
        if line.get_max_frequency_per_hour('peak') <= 0:
            continue
        if not hasattr(ops, 'compute_max_affordable_ai_schedule'):
            continue
        targets = dict(ops.compute_max_affordable_ai_schedule(line, current_year) or {})
        if all(float(targets.get(p, 0) or 0) <= 0 for p in ('peak', 'off_peak', 'night')):
            # Never take an open line out of service: keep at least minimal service.
            targets = dict(AI_MIN_SERVICE_SCHEDULE)
        current = _ai_planned_schedule(ops, line)
        peak = float(current.get('peak', 0) or 0)
        off_peak = float(current.get('off_peak', 0) or 0)
        night = float(current.get('night', 0) or 0)
        target_peak = float(targets.get('peak', 0) or 0)
        target_off_peak = float(targets.get('off_peak', 0) or 0)
        target_night = float(targets.get('night', 0) or 0)

        if (
            line_name in force_line_names
            or abs(peak - target_peak) > 1e-6
            or abs(off_peak - target_off_peak) > 1e-6
            or abs(night - target_night) > 1e-6
        ):
            try:
                _ai_set_schedule(ops, line, 'peak', target_peak)
                _ai_set_schedule(ops, line, 'off_peak', target_off_peak)
                _ai_set_schedule(ops, line, 'night', target_night)
                planned = _ai_planned_schedule(ops, line)
                updated.append({
                    'line': line_name,
                    'peak': float(planned.get('peak', target_peak) or 0),
                    'off_peak': float(planned.get('off_peak', target_off_peak) or 0),
                    'night': float(planned.get('night', target_night) or 0),
                })
            except Exception:
                pass
    return updated


def _format_ai_schedule_entry(entry) -> str:
    """Format one line's schedule for AI Watch."""
    from game_presets import format_schedule_frequency

    if isinstance(entry, dict):
        line_name = entry.get('line', entry.get('line_name', ''))
        if 'peak' in entry or 'off_peak' in entry or 'night' in entry:
            peak = float(entry.get('peak', 0) or 0)
            off_peak = float(entry.get('off_peak', 0) or 0)
            night = float(entry.get('night', 0) or 0)
            return (
                f"{line_name} (peak {format_schedule_frequency(peak)}, "
                f"off-peak {format_schedule_frequency(off_peak)}, "
                f"night {format_schedule_frequency(night)})"
            )
        return str(line_name or entry)
    return str(entry)


def _format_ai_action(action_name: str, result: dict) -> str:
    """Format AI action result for AI Watch display. Returns human-readable description."""
    if action_name == 'assign_trainset':
        line = result.get('line', '')
        return f"Assigned trainset to line {line}"
    if action_name == 'add_station':
        line_name = result.get('line_name', result.get('line', ''))
        name = result.get('station_name', '')
        pt = result.get('point', result.get('grid_point'))
        if pt is not None:
            x, y = pt[0], pt[1] if isinstance(pt, (list, tuple)) and len(pt) >= 2 else (pt, pt)
            return f"Added station {name} to line {line_name} at ({int(x)},{int(y)})"
        return f"Added station {name} to line {line_name}"
    if action_name == 'extend_line':
        line_name = result.get('line_name', '')
        cost = result.get('cost', 0)
        pts = result.get('additional_points', result.get('points', []))
        if pts:
            p = pts[0]
            x, y = (p[0], p[1]) if isinstance(p, (list, tuple)) and len(p) >= 2 else (p, p)
            return f"Extended line {line_name} toward ({int(x)},{int(y)}) for ${fmt_money(cost)}"
        return f"Extended line {line_name} for ${fmt_money(cost)}"
    if action_name == 'abandon_line':
        line_name = result.get('line_name', '')
        if result.get('follow_up'):
            return f"Abandoned line {line_name} and started replacement"
        return f"Abandoned line {line_name} (listed on marketplace)"
    if action_name == 'create_line':
        line_name = result.get('line_name', '')
        pts = result.get('points', [])
        cost = result.get('cost', 0)
        if len(pts) >= 2:
            p1, p2 = pts[0], pts[-1]
            x1, y1 = (p1[0], p1[1]) if isinstance(p1, (list, tuple)) else (p1, p1)
            x2, y2 = (p2[0], p2[1]) if isinstance(p2, (list, tuple)) else (p2, p2)
            return f"Built line {line_name} from ({int(x1)},{int(y1)}) to ({int(x2)},{int(y2)}) for ${fmt_money(cost)}"
        return f"Built line {line_name} for ${fmt_money(cost)}"
    if action_name == 'buy':
        item = result.get('item')
        item_name = result.get('item_name', result.get('line', ''))
        price = result.get('price', 0)
        if result.get('item') == 'line' or result.get('line'):
            return f"Bought line {item_name} from marketplace for ${fmt_money(price)}"
        return f"Bought {item_name} for ${fmt_money(price)}"
    if action_name == 'rent_workers':
        worker = result.get('worker', '')
        qty = result.get('quantity', 1)
        return f"Rented {qty} {worker}(s)"
    if action_name == 'merge':
        acq = result.get('acquirer')
        acq_name = acq.get_name() if acq and hasattr(acq, 'get_name') else result.get('acquirer_name', '')
        return f"Merged into {acq_name}" if acq_name else "Company merged"
    if action_name == 'pass':
        return "Passed"
    if action_name == 'set_fares':
        lines = result.get('lines', [])
        return f"Adjusted fares on {len(lines)} line(s)" if lines else "Adjusted fares"
    if action_name == 'adjust_worker_salary':
        adj = result.get('adjustments') or []
        if not adj:
            return "Adjusted worker salaries"
        parts = [f"{a.get('worker', 'Worker')} {a.get('from', 0):.1f}x→{a.get('to', 0):.1f}x" for a in adj[:3]]
        return "Raised salaries to avoid strikes: " + ", ".join(parts)
    if action_name == 'set_schedule':
        lines = result.get('lines', [])
        if not lines:
            return "Updated schedule"
        if len(lines) == 1:
            return f"Set schedule on {_format_ai_schedule_entry(lines[0])}"
        parts = [_format_ai_schedule_entry(entry) for entry in lines[:4]]
        suffix = f" (+{len(lines) - len(parts)} more)" if len(lines) > len(parts) else ""
        return f"Set schedule on {len(lines)} line(s): {'; '.join(parts)}{suffix}"
    if action_name == 'draft_law':
        return f"Lawyers ({result.get('lawyers', 1)}) drafting a law: {result.get('law_type', '')}"
    if action_name == 'submit_law':
        return f"Submitted law {result.get('law_type', '')}: {str(result.get('message', ''))[:100]}"
    if action_name == 'lobby':
        amount = result.get('amount', result.get('spent', 0))
        option_id = result.get('option_id', '')
        option_labels = {
            'drop_excuse': 'drop lawsuit excuse',
            'tax_break': 'tax break',
            'reduce_property_tax_5': 'reduce property tax 5%',
            'reduce_wealth_tax': 'reduce wealth tax 0.1 point',
            'increase_property_tax_5': 'increase property tax 5%',
            'one_time_grant': 'one-time grant',
            'pass_law': 'delay lawsuit checks',
            'area_protection': 'area protection',
            'influence_seat': 'influence seat',
            'influence_tiebreaker': 'influence tiebreaker',
            'gov_attack': 'government penalty',
            'add_lawsuit_excuse': 'trigger audit',
            'audit_target': 'force audit',
            'worker_protection': 'worker protection law',
            'receive_funding': 'government funding',
            'redirect_funding': 'redirect funding',
            'block_funding': 'block funding',
        }
        label = option_labels.get(option_id, option_id or 'lobby')
        return f"Lobbied for {label} (${fmt_money(amount)})"
    return action_name


def _straight_line_crosses_land(p1: tuple, p2: tuple, game_map, preset_name: str) -> bool:
    """True if the straight line from p1 to p2 crosses land (reject). False if mostly over water (ferry - allow).
    Straight lines across water (ferries) are OK; shortcuts across land must use streets."""
    from map_preset_loader import get_map_bounds, load_map_preset, preset_has_water_areas
    if not preset_name or not preset_has_water_areas(preset_name):
        return False
    try:
        bounds = get_map_bounds(preset_name)
        if not bounds or 'min_lat' not in bounds:
            return False
        w, h = max(1, game_map.width), max(1, game_map.height)
        min_lat, max_lat = bounds['min_lat'], bounds['max_lat']
        min_lon, max_lon = bounds['min_lon'], bounds['max_lon']
        if max_lon - min_lon == 0 or max_lat - min_lat == 0:
            return False

        def _grid_to_latlon(x, y):
            lat = min_lat + (y / h) * (max_lat - min_lat)
            lon = min_lon + (x / w) * (max_lon - min_lon)
            return (lat, lon)

        preset = load_map_preset(preset_name)
        if not preset or not hasattr(preset, 'is_water_location'):
            return False
        try:
            argcount = preset.is_water_location.__code__.co_argcount
            is_water = (lambda lat, lon: preset.is_water_location(lat, lon, None)) if argcount >= 3 else (lambda lat, lon: preset.is_water_location(lat, lon))
        except Exception:
            return False

        # Sample 8 points along the line (excluding endpoints - they're population points on land)
        x1, y1 = float(p1[0]), float(p1[1])
        x2, y2 = float(p2[0]), float(p2[1])
        water_count = 0
        for i in range(1, 9):
            t = i / 9.0
            x = x1 + t * (x2 - x1)
            y = y1 + t * (y2 - y1)
            lat, lon = _grid_to_latlon(x, y)
            if is_water(lat, lon):
                water_count += 1
        # If majority over water -> ferry, allow (return False = does not cross land)
        # If majority over land -> land shortcut, reject (return True = crosses land)
        return water_count < 4
    except Exception:
        return False


def _try_build_ferry_line(ops, player, game_map, spendable: int, current_year: int, points_with_pop: list = None, rng: random.Random = None, existing_routes: list = None, preset=None) -> Optional[dict]:
    """Build a ferry line as a straight segment across water using preset-provided segments only.
    Does NOT use the population-point build system; ferry candidates must come from get_preset_ferry_segment_points.
    Adds endpoint stations on success. Returns None if preset does not provide ferry segments.
    preset: optional pre-loaded map preset (avoids repeated load_map_preset)."""
    rng = rng or random.Random()
    preset_name = getattr(game_map, 'map_preset_name', None)
    if not preset_name:
        return None
    try:
        from map_preset_loader import preset_has_water_areas, get_preset_ferry_segment_points
        if not preset_has_water_areas(preset_name):
            return None
    except Exception:
        return None

    if not _ai_ferries_proven(ops, player):
        return None
    if existing_routes is None:
        existing_routes = _get_existing_line_routes_for_overlap(ops, game_map)
    pop_map = getattr(game_map, "population", None) or {}
    from game_presets import AI_FERRY_CANDIDATES, AI_FERRY_MAIN_TERMINAL_RADIUS_GRID
    main_terminal = _ai_ferry_main_terminal(ops, player, game_map, pop_map)
    # Candidates: crossings from the company's main terminal (if it has one), crossings between
    # the busiest shores, and a random sample of other crossings.
    # First of all: straight across the water between the busiest places. The rest only when none of these pays.
    from game_presets import AI_FERRY_LOOKAHEAD_YEARS, AI_FERRY_RIVER_CROSSINGS
    from map_preset_utils import ai_river_crossing_candidates
    judged_year = min(int(current_year) + int(AI_FERRY_LOOKAHEAD_YEARS), int(ops.get_timeline_end_year()))
    rivers = [seg for seg in ai_river_crossing_candidates(preset_name, game_map, AI_FERRY_RIVER_CROSSINGS)
              if not _segment_overlaps_existing_routes(seg[0], seg[-1], existing_routes, game_map=game_map)]
    paying = any(_ai_ferry_expected_net(ops, player, seg, judged_year) > 0 for seg in rivers)
    segments = []
    if main_terminal is not None and not paying:
        segments += list(get_preset_ferry_segment_points(
            preset_name, game_map, current_year, max_points=AI_FERRY_CANDIDATES,
            existing_line_routes=existing_routes, rng=rng, preset=preset, start_near=main_terminal,
        ) or [])
    for sample_rng in (() if paying else (None, rng)):
        segments += list(get_preset_ferry_segment_points(
            preset_name, game_map, current_year, max_points=AI_FERRY_CANDIDATES,
            existing_line_routes=existing_routes, rng=sample_rng, preset=preset,
        ) or [])
    segments = [list(seg) for seg in rivers + segments if len(seg) >= 2]
    if not segments:
        return None
    # Build the crossing expected to earn the most: its riders from the trip matrix (people near
    # both terminals choosing between walking, the existing lines and this ferry) at this year's
    # fare, less a year of running one boat and the two terminals. Crossings that would lose
    # money are not built. Routes near the main terminal get a small bonus and start there.
    scored = []
    seen = set()
    # A company with no line yet builds the best crossing there is, even one expected to lose money, on
    # maps where it could not open a railway instead.
    from ai_specialties import CITY_RAIL, map_allowed_specialties
    first_line = (_ai_line_jobs(ops, player) == 0 and not _AI_OPENER_MUST_PAY
                  and CITY_RAIL not in map_allowed_specialties(preset_name))
    for seg in segments:
        key = tuple(sorted(((round(seg[0][0], 2), round(seg[0][1], 2)), (round(seg[-1][0], 2), round(seg[-1][1], 2)))))
        if key in seen:
            continue
        seen.add(key)
        if main_terminal is not None:
            mx, my = main_terminal
            if math.hypot(seg[-1][0] - mx, seg[-1][1] - my) < math.hypot(seg[0][0] - mx, seg[0][1] - my):
                seg = seg[::-1]
            near_main = math.hypot(seg[0][0] - mx, seg[0][1] - my) <= AI_FERRY_MAIN_TERMINAL_RADIUS_GRID
        else:
            near_main = False
        net = _ai_ferry_expected_net(ops, player, seg, judged_year)
        if net <= 0 and not first_line:
            continue
        scored.append((net * (1.25 if near_main else 1.0), seg))
    scored.sort(key=lambda t: -t[0])
    segments = [seg for _net, seg in scored]
    if main_terminal is None:
        # The first line's busier end becomes the main terminal: start the route there.
        def _busier_end_first(seg):
            a = _population_at_or_near(seg[0][0], seg[0][1], pop_map, radius=2)
            b = _population_at_or_near(seg[-1][0], seg[-1][1], pop_map, radius=2)
            return seg[::-1] if b > a else seg
        segments = [_busier_end_first(seg) for seg in segments]

    for road_points in segments:
        if len(road_points) < 2:
            continue
        points = [(float(p[0]), float(p[1])) for p in road_points]
        p1 = points[0]
        p2 = points[-1]
        # Never build ferries from/to low-pop shore endpoints (wide radius matches OSM road AI).
        if _population_at_or_near(p1[0], p1[1], pop_map, radius=10) < 80:
            continue
        if _population_at_or_near(p2[0], p2[1], pop_map, radius=10) < 80:
            continue
        # Pre-filter: segment must stay within ferry proximity of water when tile_system is available.
        ts = getattr(game_map, "tile_system", None)
        if ts and hasattr(ts, "is_segment_near_water"):
            ok_seg = True
            for i in range(len(points) - 1):
                ax, ay = points[i]
                bx, by = points[i + 1]
                try:
                    from game_presets import FERRY_MAX_DISTANCE_FROM_WATER_M
                    if not ts.is_segment_near_water(
                        ax, ay, bx, by, FERRY_MAX_DISTANCE_FROM_WATER_M, skip_osm=False
                    ):
                        ok_seg = False
                        break
                except Exception:
                    ok_seg = False
                    break
            if not ok_seg:
                continue
        else:
            # No tile system: use preset water proximity only (no OSM during scoring).
            from game_presets import FERRY_MAX_DISTANCE_FROM_WATER_M
            from operations import _ferry_segment_near_water
            ok_seg = True
            for i in range(len(points) - 1):
                ax, ay = points[i]
                bx, by = points[i + 1]
                if not _ferry_segment_near_water(
                    game_map, ax, ay, bx, by, max_distance_m=FERRY_MAX_DISTANCE_FROM_WATER_M
                ):
                    ok_seg = False
                    break
            if not ok_seg:
                continue
        total_length = sum(
            math.hypot(points[i + 1][0] - points[i][0], points[i + 1][1] - points[i][1])
            for i in range(len(points) - 1)
        )
        if total_length < 0.55:  # MIN_LINE_LENGTH_GRID
            continue
        overlaps = False
        for i in range(len(points) - 1):
            if _segment_overlaps_existing_routes(
                points[i], points[i + 1], existing_routes, game_map=game_map,
            ):
                overlaps = True
                break
        if overlaps:
            continue
        cost = max(15, int(FERRY_LENGTH_COST_PER_UNIT * total_length * _ai_line_cost_factor(True)))
        if cost > spendable or not _ai_can_afford_line_with_two_stations(ops, player, cost):
            continue
        elev = ['water'] * max(1, len(points) - 1)
        cost_info = {'cost': cost, 'length': total_length, 'points_count': len(points), 'elevation_levels': elev}
        line_name = _generate_ai_line_name(
            player, rng, ops=ops, route_points=points, current_year=current_year, kind='ferry',
        )
        try:
            if hasattr(ops, "_validate_ferry_route"):
                vr = ops._validate_ferry_route(points)
                if not vr.get("success"):
                    continue
            snapshot = _ai_build_snapshot(ops, player)
            result = _ai_submit_build(ops, player, 'create_line', name=line_name, points=points,
                elevation_levels=elev,
                is_ferry_line=True,
                is_bus_line=False,
            )
            if result.get('success', True):
                result['line_name'] = line_name
                result['points'] = points
                result['cost'] = cost
                if not _ai_open_line_with_two_stations(
                    ops, player, line_name, points, is_bus_line=False, service_type="commuter",
                    is_ferry_line=True,
                ):
                    _ai_withdraw_new_builds(ops, player, snapshot)  # no room for its two terminals
                    continue
                if main_terminal is None:
                    player.ai_ferry_main_terminal = (float(points[0][0]), float(points[0][1]))
                return result
        except Exception:
            continue
    return None


def _ai_open_waiting_ferry(ops, player) -> list:
    """End of a turn in which a company that builds ferries started no line: open a ferry if one should
    pay. It costs little, so a company that loses money (and searches no further) can afford it too."""
    global _AI_TURN_SPECIALTY
    from ai_specialties import FERRY, specialties_of
    from game_presets import AI_FERRY_MIN_CASH
    money = int(ops.get_player_money(player))
    if (FERRY not in specialties_of(player) or not player.get_line_names() or not _ai_ferries_proven(ops, player)
            or money < ops.inflate_economic_value(AI_FERRY_MIN_CASH, max_factor=10.0)):
        return []
    kind, _AI_TURN_SPECIALTY = _AI_TURN_SPECIALTY, FERRY
    try:
        year = int(ops.get_year())
        line = _try_build_ferry_line(ops, player, ops.get_map(), money // 2, year, rng=_ai_rng(player, year, ops))
    finally:
        _AI_TURN_SPECIALTY = kind
    return [('create_line', line)] if _ai_line_create_result_ok(line) else []


def _ai_ferries_proven(ops, player) -> bool:
    """Whether the company may open one more ferry: every one it has ran a full year, and together they
    made money (crossings lie close together, and a rival's tunnel can empty all of them)."""
    lines = ops.get_map().get_lines_by_name() or {}
    if any(b.get('player') is player and b.get('type') == 'line' and (b.get('data') or {}).get('is_ferry_line')
           for b in ops.get_build_queue() or []):
        return False
    report = {e.get('name'): e for e in (getattr(player, 'last_earnings_report', None) or {}).get('lines') or []}
    ferries = [name for name in player.get_line_names() or [] if _line_is_ferry(lines.get(name))]
    if any(not (report.get(name) or {}).get('fares') for name in ferries):
        return False
    return not ferries or sum(float(report[name].get('net') or 0) for name in ferries) > 0


def _ai_ferry_planning_speed(ops, player) -> float:
    """Speed (mph) to plan a ferry route with: the company's boats, else the boats for sale."""
    from vehicle import Ferry as FerryVessel, Boat
    boats = [v for v in (getattr(player, 'ferries', None) or []) if isinstance(v, (FerryVessel, Boat))]
    speeds = [float(getattr(v, 'average_speed', 0) or 0) for v in boats]
    if not any(speeds):
        try:
            year = int(ops.get_year())
            for sale in ops.game.get_marketplace().get_available_items(year) or []:
                v = sale.get_item() if hasattr(sale, 'get_item') else None
                if isinstance(v, (FerryVessel, Boat)) and int(getattr(v, 'year_introduced', 0) or 0) <= year:
                    speeds.append(float(getattr(v, 'average_speed', 0) or 0))
        except Exception:
            pass
    speeds = sorted(s for s in speeds if s > 0)
    return speeds[len(speeds) // 2] if speeds else 6.0


def _ai_ferry_expected_net(ops, player, seg, current_year: int) -> float:
    """Yearly profit a ferry along ``seg`` should make: its riders from the trip matrix at this
    year's fare, less a year of one boat running (AI_FERRY_EXPECTED_SERVICE_HOURS) and the upkeep
    of its two terminals. Negative (not worth building) when it cannot be estimated."""
    try:
        import ridership_matrix
        from game_presets import AI_FERRY_EXPECTED_SERVICE_HOURS, FERRY_PACE, FERRY_TERMINAL_MAINTENANCE_PER_YEAR, steady_pace
        from inflation_utils import get_inflation_factor
        pts = [(float(p[0]), float(p[1])) for p in seg]
        year = int(current_year)
        speed = _ai_ferry_planning_speed(ops, player)
        fare = ops.planned_line_fare(year, _route_polyline_length(pts) * ops.get_map().miles_per_grid_unit(), speed)
        riders = ridership_matrix.estimate_planned_route_riders(
            ops, pts, year, speed_mph=speed, fare=float(fare),
            stops=[pts[0], pts[-1]], pace=steady_pace(getattr(player, 'ferries', None), FERRY_PACE),
        )
        revenue = float(riders) * float(fare) * ops.fare_keep_share(player, year)
        running = float(ops.get_schedule_operating_cost_per_train_hour(year)) * float(AI_FERRY_EXPECTED_SERVICE_HOURS)
        terminals = 2.0 * float(FERRY_TERMINAL_MAINTENANCE_PER_YEAR) * float(get_inflation_factor(year, max_factor=5.5))
        return revenue - running - terminals
    except Exception:
        return -1.0


def _ai_ferry_main_terminal(ops, player, game_map, pop_map):
    """The company's main ferry terminal (grid point), or None before its first ferry line. Games
    saved before main terminals take the busiest end of the company's existing ferry lines."""
    main = getattr(player, 'ai_ferry_main_terminal', None)
    if main is not None:
        return main
    lines = game_map.get_lines_by_name() or {}
    ends = []
    for name in player.get_line_names() or []:
        line = lines.get(name)
        if line is None or not _line_is_ferry(line):
            continue
        route = list(line.get_route() or [])
        if len(route) >= 2:
            ends.extend([route[0], route[-1]])
    if not ends:
        return None
    best = max(ends, key=lambda p: _population_at_or_near(float(p[0]), float(p[1]), pop_map, radius=10))
    player.ai_ferry_main_terminal = (float(best[0]), float(best[1]))
    return player.ai_ferry_main_terminal


def _population_at_or_near(px: float, py: float, pop_map: dict, radius: int = 5) -> int:
    """Get population at grid point or nearest cell within radius. For maps with sparse population grids."""
    if not isinstance(pop_map, dict) or not pop_map:
        return 0
    ix, iy = int(round(px)), int(round(py))
    try:
        pop = int(pop_map.get((ix, iy), 0) or 0)
    except (TypeError, ValueError):
        pop = 0
    if pop > 0:
        return pop
    for r in range(1, radius + 1):
        for dx in range(-r, r + 1):
            for dy in range(-r, r + 1):
                if dx * dx + dy * dy <= r * r:
                    try:
                        p = int(pop_map.get((ix + dx, iy + dy), 0) or 0)
                    except (TypeError, ValueError):
                        p = 0
                    if p > 0:
                        return p
    return 0


def _ai_point_near_population_anchor(point, anchor, max_dist: float = None) -> bool:
    """True when point is within one grid unit of a scored population anchor."""
    if point is None or anchor is None:
        return False
    cap = AI_POPULATION_ANCHOR_RADIUS_GRID if max_dist is None else float(max_dist)
    return math.hypot(float(point[0]) - float(anchor[0]), float(point[1]) - float(anchor[1])) <= cap + 1e-6


def _ai_population_at_anchor(game_map, x: float, y: float) -> int:
    """Population within one grid unit of a population anchor (not a wide search radius)."""
    if game_map is None:
        return 0
    pop_map = getattr(game_map, 'population', None) or {}
    if not pop_map:
        return 0
    r = max(1, int(math.ceil(AI_POPULATION_ANCHOR_RADIUS_GRID)))
    try:
        from map_preset_utils import population_at_or_near as _preset_pop_at_or_near
        return int(_preset_pop_at_or_near(float(x), float(y), pop_map, radius=r) or 0)
    except Exception:
        return _population_at_or_near(float(x), float(y), pop_map, radius=r)


def _ai_route_endpoints_match_pop_anchors(route_points, anchor_a, anchor_b) -> bool:
    if not route_points or len(route_points) < 2:
        return False
    start, end = route_points[0], route_points[-1]
    forward = (
        _ai_point_near_population_anchor(start, anchor_a)
        and _ai_point_near_population_anchor(end, anchor_b)
    )
    reverse = (
        _ai_point_near_population_anchor(start, anchor_b)
        and _ai_point_near_population_anchor(end, anchor_a)
    )
    return forward or reverse


def _ai_orient_route_to_pop_anchors(route_points, anchor_a, anchor_b) -> Optional[list]:
    if not route_points or len(route_points) < 2:
        return None
    if not _ai_route_endpoints_match_pop_anchors(route_points, anchor_a, anchor_b):
        return None
    start, end = route_points[0], route_points[-1]
    if (
        _ai_point_near_population_anchor(start, anchor_b)
        and _ai_point_near_population_anchor(end, anchor_a)
    ):
        return list(reversed(route_points))
    return list(route_points)


def _ai_population_near_point(game_map, x: float, y: float, radius: int = 4) -> int:
    """Population at (x,y) for AI station rules; 0 if none. OSM presets use geodesic-capped preset lookup."""
    if game_map is None:
        return 0
    # Cache preset population lookups: OSM presets can make this expensive (geodesic caps + included-point checks).
    # Keyed by a rounded grid coordinate and the current population signature so deletions/edits invalidate naturally.
    try:
        sig = _population_cache_signature(game_map)
        cache = getattr(game_map, "_ai_station_pop_cache", None)
        if not isinstance(cache, dict):
            cache = {}
            setattr(game_map, "_ai_station_pop_cache", cache)
        # Round to 3 decimals to keep cache stable for near-identical float points (extensions / interpolation).
        key = (round(float(x), 3), round(float(y), 3), int(radius), sig)
        if key in cache:
            return cache[key]
    except Exception:
        cache = None
        key = None
    pop_map = getattr(game_map, 'population', None) or {}
    try:
        from map_preset_loader import get_preset_ai_station_population
        val = get_preset_ai_station_population(game_map, x, y, pop_map)
    except Exception:
        val = _population_at_or_near(x, y, pop_map, radius=radius)
    if cache is not None and key is not None:
        try:
            cache[key] = int(val or 0)
            # Prevent unbounded growth on long sessions.
            if len(cache) > 15000:
                cache.clear()
        except Exception:
            pass
    return int(val or 0)


def _ops_resolve_game_map(ops):
    """Resolve the live game map for AI helpers; prefer ops.get_map() (used by Operations and unit tests)."""
    if not ops:
        return None
    if hasattr(ops, 'get_map'):
        try:
            m = ops.get_map()
            if m is not None:
                return m
        except Exception:
            pass
    g = ops.get_game() if hasattr(ops, 'get_game') else None
    if g is not None and hasattr(g, 'get_map'):
        try:
            return g.get_map()
        except Exception:
            pass
    return None


def _get_ai_planned_stop_spacing(ops, is_bus: bool) -> float:
    """Grid units between the stops of the lines this turn's company builds."""
    from ai_specialties import stop_spacing_grid
    spacing = stop_spacing_grid(_AI_TURN_SPECIALTY, ops.get_map())
    return float(spacing or _ai_spacing_for_service('local', is_bus=bool(is_bus)) or AI_LOCAL_STOP_SPACING_GRID)


# A planned line this close (miles) to one that is ordered, or open but not yet carrying anybody,
# will share its riders with it; the ridership model knows only the lines that run.
AI_COMING_LINE_MILES = 0.25


def _ai_coming_line_points(ops):
    """Points along every company's lines that are being built or carried nobody last year."""
    lines = ops.get_map().get_lines_by_name() or {}
    queue = ops.get_build_queue() or []
    key = (int(ops.get_year()), len(queue), len(lines), sum(1 for l in lines.values() if getattr(l, 'vehicles', None)))
    kept = getattr(ops, '_ai_coming_lines_cache', None)
    if kept is not None and kept[0] == key:
        return kept[1]
    import numpy as np
    routes = [(b.get('data') or {}).get('points') for b in queue if b.get('type') in ('line', 'line_extension')]
    for line in lines.values():
        if not _line_is_ferry(line) and int(ops.get_line_previous_year_ridership(line) or 0) <= 0:
            routes.append(line.get_route())
    points = []
    for route in routes:
        route = [(float(p[0]), float(p[1])) for p in route or []]
        for a, b in zip(route, route[1:]):
            steps = max(1, int(math.dist(a, b) / 0.2))
            points += [(a[0] + (b[0] - a[0]) * i / steps, a[1] + (b[1] - a[1]) * i / steps) for i in range(steps + 1)]
    points = np.array(points, dtype=np.float64).reshape(-1, 2)
    ops._ai_coming_lines_cache = (key, points)
    return points


def _ai_share_beside_coming_lines(ops, route_points) -> float:
    """How much of a planned route (0 to 1) runs within AI_COMING_LINE_MILES of such lines."""
    try:
        near = _ai_coming_line_points(ops)
        if not len(near):
            return 0.0
        import numpy as np
        reach = AI_COMING_LINE_MILES / max(1e-6, float(ops.get_map().miles_per_grid_unit()))
        spots = []
        for a, b in zip(route_points, route_points[1:]):
            steps = max(1, int(math.dist(a[:2], b[:2]) / 0.2))
            spots += [(a[0] + (b[0] - a[0]) * i / steps, a[1] + (b[1] - a[1]) * i / steps) for i in range(steps)]
        spots.append(tuple(route_points[-1][:2]))
        spots = np.array(spots, dtype=np.float64)
        d2 = ((spots[:, None, :] - near[None, :, :]) ** 2).sum(axis=2).min(axis=1)
        return float((d2 <= reach * reach).mean())
    except Exception:
        return 0.0


def _ai_early_losses_affordable(ops, player, cost: float, profit_in) -> bool:
    """Whether a new company with lines can pay ``cost`` for another and still carry its losses
    and the new line's (``profit_in(years)``: its yearly profit that many years on) for
    AI_EARLY_LOSS_YEARS_HELD years; not before each line it has ran a full year. Always True for a
    first line and for older companies with a line that pays."""
    if (player is None or not getattr(player, 'is_ai', False) or not player.get_line_names()
            or not _ai_must_invest(ops, player)):
        return True
    report = getattr(player, 'last_earnings_report', None) or {}
    ran = {entry.get('name') for entry in report.get('lines') or [] if float(entry.get('running') or 0) > 0}
    if not set(player.get_line_names()) <= ran:
        return False
    from game_presets import AI_EARLY_EXPANSION_RESERVE, AI_EARLY_LOSS_YEARS_HELD, AI_EARLY_NEAR_YEARS
    losing = max(0.0, -float(getattr(player, 'last_year_net', 0) or 0))
    credit = 0 if _ai_early_years(ops, player) else _AI_BUILD_CREDIT
    left = (float(ops.get_player_money(player)) + credit - cost
            - float(ops.inflate_economic_value(AI_EARLY_EXPANSION_RESERVE, max_factor=10.0)))
    # (the line it has usually grows out of its losses by itself, as long as the money lasts: another one
    # must not take that money, its own first thin years counted)
    if left < losing * AI_EARLY_LOSS_YEARS_HELD:
        return False
    at_first = max(0.0, -float(profit_in(1)))
    if left < (losing + at_first) * AI_EARLY_LOSS_YEARS_HELD:
        return False
    # (and the new line must make money by then: several that all wait for better times ruin a company)
    return float(profit_in(AI_EARLY_NEAR_YEARS)) > 0


def _estimate_line_profit(
    pop1: int,
    pop2: int,
    dist: float,
    est_cost: int,
    current_year: int,
    game_start_year: int = 1830,
    ops=None,
    route_points: list = None,
    existing_routes: list = None,
    player=None,
    interior_max_pop: int = 0,
    is_bus: bool = None,
    years_ahead: int = None,
) -> float:
    """What a planned line should earn in a year once it runs: its fares after income tax less what it costs to run
    (Operations.estimate_planned_line_yearly_costs), AI_PROFIT_LOOKAHEAD_YEARS from now, as it
    takes a while to build and fares and travel grow. ``is_bus`` None: by the company's kind.
    ``years_ahead``: the year to judge it by instead. A new company with lines must also be able
    to carry the new one's losses until then (AI_EARLY_LOSS_YEARS_HELD): 0 or less otherwise."""
    if ops is not None and hasattr(ops, 'estimate_planned_line_yearly_costs'):
        from game_presets import AI_EARLY_PROFIT_LOOKAHEAD_YEARS, AI_PROFIT_LOOKAHEAD_YEARS
        ahead = (AI_EARLY_PROFIT_LOOKAHEAD_YEARS if player is not None and getattr(player, 'is_ai', False)
                 and _ai_early_years(ops, player) else AI_PROFIT_LOOKAHEAD_YEARS)
        if years_ahead is not None:
            ahead = years_ahead
        if is_bus is None:
            is_bus = _ai_turn_build_mode(ops, current_year) == 'bus'
        build_cost, build_year = float(est_cost or 0), int(current_year)
        growth = _ai_rider_growth(ops, player, ahead)
        current_year = min(int(current_year) + int(ahead), int(ops.get_timeline_end_year()))
        yearly_costs = ops.estimate_planned_line_yearly_costs(
            route_points if route_points and len(route_points) > 2 else dist, current_year, player,
            is_bus=is_bus, stop_spacing=_get_ai_planned_stop_spacing(ops, is_bus))
    else:
        yearly_costs, growth = 0.0, 1.0
        build_cost, build_year = float(est_cost or 0), int(current_year)
    del est_cost, game_start_year, existing_routes  # payback callers compare cost separately
    keep = ops.fare_keep_share(player, current_year) if hasattr(ops, 'fare_keep_share') else 1.0
    if dist <= 0:
        return 0.0
    if ops is not None and route_points and len(route_points) >= 2 and interior_max_pop <= 0:
        interior_fn = getattr(ops, '_ai_guard_interior_max_pop', None)
        if callable(interior_fn):
            try:
                interior_max_pop = int(interior_fn(ops.get_map(), route_points) or 0)
            except Exception:
                interior_max_pop = 0
    estimate_fn = None
    if ops is not None:
        estimate_fn = getattr(ops, 'estimate_planned_line_annual_profit', None)
        if estimate_fn is None:
            estimate_fn = getattr(ops, '_ai_planned_line_gross_annual_revenue_floor', None)
    if callable(estimate_fn):
        try:
            beside = (_ai_share_beside_coming_lines(ops, route_points)
                      if route_points and len(route_points) >= 2 else 0.0)
            share = ((1.0 - 0.9 * beside) * _ai_planned_quality_factor(is_bus) * keep
                     * _ai_experience_factor(ops, bool(is_bus)) * growth)
            gross = float(estimate_fn(
                int(pop1), int(pop2), float(dist), int(current_year),
                interior_max_pop=int(interior_max_pop),
                route_points=route_points, player=player, is_bus=bool(is_bus),
            ))
            profit = gross * share - yearly_costs
            best_fleet = 1
            # (more vehicles bring at most a few times their number: a route with too few riders for
            # that is not worked out again)
            for fleet, fleet_cost in _ai_planned_fleets(ops, player, build_cost, is_bus) if gross > 0 else ():
                fleet_costs = fleet_cost + ops.estimate_planned_line_yearly_costs(
                    route_points if route_points and len(route_points) > 2 else dist, current_year, player,
                    is_bus=is_bus, stop_spacing=_get_ai_planned_stop_spacing(ops, is_bus), vehicles=fleet)
                if gross * share * fleet * AI_FLEET_MOST_GAIN <= fleet_costs:
                    break
                fleet_profit = float(estimate_fn(
                    int(pop1), int(pop2), float(dist), int(current_year),
                    interior_max_pop=int(interior_max_pop),
                    route_points=route_points, player=player, vehicles=fleet, is_bus=bool(is_bus),
                )) * share - fleet_costs
                if fleet_profit < 1.5 * profit and fleet_profit < 0:
                    break   # (much worse than with fewer: more still would not help)
                if fleet_profit > profit:
                    profit, best_fleet = fleet_profit, fleet
            if profit > 0 and years_ahead is None and not _ai_early_losses_affordable(
                    ops, player, build_cost, lambda years: _estimate_line_profit(
                        pop1, pop2, dist, build_cost, build_year, ops=ops, route_points=route_points,
                        player=player, interior_max_pop=interior_max_pop, is_bus=is_bus, years_ahead=years)):
                return 0.0
            ops._ai_best_fleet = best_fleet   # (_ai_borrow_for_build pays for that many)
            return profit
        except Exception:
            pass
    connection_value = (pop1 * pop2) / max(0.1, dist)
    if interior_max_pop > 0:
        connection_value = max(
            connection_value,
            interior_max_pop * max(pop1, pop2, max(1, interior_max_pop * 0.25)) / max(0.1, dist),
        )
    from inflation_utils import get_nominal_fare_cap
    gsy = 1830
    _, fare_cap = get_nominal_fare_cap(int(current_year), start_year=gsy, end_year=2050)
    return connection_value * float(fare_cap) * 0.5 * 1.25 * keep - yearly_costs


def _ai_line_has_pending_build(ops, player, line_name: str) -> bool:
    if not hasattr(ops, 'get_build_queue'):
        return False
    for build in ops.get_build_queue() or []:
        if build.get('player') != player:
            continue
        data = build.get('data') or {}
        if build.get('type') == 'line' and data.get('name') == line_name:
            return True
        if build.get('type') == 'line_extension' and data.get('line_name') == line_name:
            return True
        if build.get('type') == 'station' and line_name in (data.get('line_names') or []):
            return True
    return False


def _ai_line_is_stuck_understationed(
    ops, game_map, line_name: str, line, points_with_pop, player,
) -> bool:
    """True when a line has fewer than two stations and cannot add another this turn."""
    if not line or not line_name:
        return False
    stations = line.get_stations() if hasattr(line, 'get_stations') else []
    if len(stations) >= 2:
        return False
    if _ai_line_has_pending_build(ops, player, line_name):
        return False
    if _line_needs_extension_before_second_station(ops, line_name, line):
        return True
    min_spacing = _get_ai_station_spacing(line_name=line_name, line=line)
    pt = _pick_station_point(
        ops, game_map, line_name, line, points_with_pop, set(),
        min_spacing=min_spacing, player=player,
    )
    return pt is None


def _try_ai_abandon_stuck_understationed_lines(
    ops, player, game_map, map_lines, points_with_pop, current_year,
    spendable: int, rng, preset=None, existing_routes=None,
) -> Optional[tuple]:
    """Abandon lines that cannot reach two stations, then open a replacement corridor."""
    for ln in list(player.get_line_names()):
        line = map_lines.get(ln)
        if line is None:
            if _ai_line_has_pending_build(ops, player, ln):
                continue
            try:
                result = ops.submit_move(player, 'list_line_for_sale', line_name=ln)
            except Exception:
                continue
            _ai_note_given_up_line(player, ln)
            return ('abandon_line', result)
        if not _ai_line_is_stuck_understationed(
            ops, game_map, ln, line, points_with_pop, player,
        ):
            continue
        try:
            result = ops.submit_move(player, 'list_line_for_sale', line_name=ln)
        except Exception:
            continue
        _ai_note_given_up_line(player, ln)
        spend = max(0, ops.get_player_money(player))
        follow_up = _try_build_line(
            ops, player, game_map, spend, current_year, points_with_pop,
            rng=rng, existing_routes=existing_routes, preset=preset,
        )
        if not _ai_line_create_result_ok(follow_up):
            follow_up = _try_extend_line(
                ops, player, game_map, spend, current_year, points_with_pop,
                rng=rng, preset=preset,
            )
        if follow_up:
            result['follow_up'] = follow_up
        return ('abandon_line', result)
    return None


def _get_game_seed(ops) -> int:
    """Game RNG seed; varies per game so AIs and naming differ each play-through."""
    game = getattr(ops, 'game', None) if ops is not None else None
    if game is not None:
        seed = getattr(game, '_ai_rng_seed', None)
        if isinstance(seed, (int, float)) and not isinstance(seed, bool):
            return int(seed) & 0xFFFFFFFF
        return id(game) & 0xFFFFFFFF
    return (id(ops) & 0xFFFFFFFF) if ops is not None else 0


def _try_build_line_stochastic(
    ops,
    player,
    game_map,
    spend_cap: int,
    current_year: int,
    points_with_pop,
    existing_routes,
    preset,
    n_attempts: int = None,
) -> Optional[dict]:
    """Try _try_build_line with several independent RNG streams.

    On dense OSM maps, later AIs in the same end-year pass see many ``existing_line_routes``.
    One RNG stream often fails (overlap, profit filter). A few fresh seeds usually find a route.
    OSM road sampling is very expensive per call, so we use fewer attempts when the preset uses it."""
    if spend_cap < 1 and not _is_first_game_year(ops, current_year):
        return None
    gs = _get_game_seed(ops)
    pid = (getattr(player, 'get_player_id', lambda: 0)() or 0)
    cap = max(int(spend_cap), 1)
    if n_attempts is None:
        uses_osm_roads = bool(preset and hasattr(preset, 'get_road_segment_points_for_ai'))
        randomness = _ai_line_creation_randomness_factor(ops)
        n_attempts = int(round((4 if uses_osm_roads else 8) * randomness))
        if uses_osm_roads and _is_first_game_year(ops, current_year) and _is_first_line_for_player(ops, player, game_map):
            n_attempts = max(3, n_attempts - 1)
    for k in range(n_attempts):
        if _ai_turn_time_exceeded(ops) or _ai_osm_build_budget_exhausted(
            ops, first_opener=_is_first_game_year(ops, current_year) and _is_first_line_for_player(ops, player, game_map),
        ):
            break
        seed_k = (gs ^ (current_year * 11003 + pid * 1301 + k * 104729)) & 0xFFFFFFFF
        arng = random.Random(seed_k)
        br = _try_build_line(
            ops, player, game_map, cap, current_year, points_with_pop,
            rng=arng, existing_routes=existing_routes, preset=preset,
        )
        if br:
            return br
    return None


def _map_width_height(game_map) -> tuple:
    """Return (width, height) for game map with defaults 100, 75."""
    w = getattr(game_map, 'width', 100) or 100
    h = getattr(game_map, 'height', 75) or 75
    return (w, h)


def _ai_rng(player, current_year: int, ops=None):
    """Per-player, per-game RNG. Uses numeric seed so behavior differs across games and between AIs."""
    pid = getattr(player, 'get_player_id', lambda: 0)() or 0
    game_seed = _get_game_seed(ops)
    # Numeric seed: deterministic within a game, but varies by game_seed so each game plays differently
    seed = (game_seed + pid * 10000 + current_year * 100) & 0xFFFFFFFF
    return random.Random(seed)


_AI_LINE_ROUTE_SUFFIXES = (" Line", " Route", " Corridor", " Shuttle", " Express", " Local", " Branch")
_AI_FERRY_ROUTE_SUFFIXES = (" Ferry", " Water Shuttle", " Harbor Route", " Ferry Route", " River Crossing")
_AI_NAME_DISAMBIGUATORS = (
    " North", " South", " East", " West", " Upper", " Lower", " Central", " Midtown", " Downtown",
)
_AI_NUMERIC_SUFFIX_RE = re.compile(
    r"(?:\(\s*\d+\s*\)|(?<=\s)\d+$|(?<=[A-Za-z])\d+$|\s+\d+\s+(?:Line|Route|Ferry|Stop|Station)$)",
    re.IGNORECASE,
)


def _ai_name_has_numeric_suffix(name: str) -> bool:
    return bool(_AI_NUMERIC_SUFFIX_RE.search((name or "").strip()))


def _ai_collect_taken_line_names(ops) -> set:
    taken = set()
    if not ops:
        return taken
    game_map = ops.get_map() if hasattr(ops, 'get_map') else None
    if game_map and hasattr(game_map, 'get_lines_by_name'):
        taken.update((game_map.get_lines_by_name() or {}).keys())
    for b in (ops.get_build_queue() if hasattr(ops, 'get_build_queue') else []) or []:
        if b.get('type') == 'line':
            n = (b.get('data') or {}).get('name')
            if n:
                taken.add(n)
    return taken


def _ai_line_name_alternatives(base: str, *, is_ferry: bool = False) -> list:
    base = (base or "").strip()
    if not base:
        return []
    suffixes = _AI_FERRY_ROUTE_SUFFIXES if is_ferry else _AI_LINE_ROUTE_SUFFIXES
    alts = []
    seen = set()
    for suf in suffixes:
        cand = f"{base}{suf}"
        if cand not in seen:
            seen.add(cand)
            alts.append(cand)
    for dis in _AI_NAME_DISAMBIGUATORS:
        for suf in suffixes[:4]:
            cand = f"{base}{dis}{suf}"
            if cand not in seen:
                seen.add(cand)
                alts.append(cand)
    return alts


def _ai_pick_unused_line_name(
    candidates, taken: set, used_bases: set = None,
) -> Optional[str]:
    for cand in candidates or []:
        c = (cand or "").strip()
        if not c or c in taken:
            continue
        if used_bases is not None and _line_name_base_key(c) in used_bases:
            continue
        return c
    return None


def _ai_station_name_alternatives(base: str) -> list:
    base = (base or "Station").strip()
    alts = [base]
    seen = {base}
    for dis in _AI_NAME_DISAMBIGUATORS:
        cand = f"{base}{dis}"
        if cand not in seen:
            seen.add(cand)
            alts.append(cand)
    for suf in (" Terminal", " Station", " Stop", " Plaza", " Square", " Junction", " Crossing"):
        cand = f"{base}{suf}"
        if cand not in seen:
            seen.add(cand)
            alts.append(cand)
    return alts


def _line_name_base_key(name: str) -> str:
    """Normalized corridor label without player suffixes or route-type suffixes."""
    s = (name or "").strip()
    if " (" in s:
        s = s.split(" (", 1)[0].strip()
    for suf in (" Line", " Route", " Corridor", " Shuttle"):
        if s.endswith(suf):
            s = s[: -len(suf)].strip()
    return s.casefold()


def _overlap_tolerance_for_map(game_map, default: float = 0.5) -> float:
    if game_map and getattr(game_map, "use_osm", False):
        try:
            from map_preset_utils import ai_grid_polyline_overlap_tolerance
            return ai_grid_polyline_overlap_tolerance(game_map)
        except Exception:
            return 0.02
    return default


def _route_dominant_street_names(
    game_map, route_points: list, preset_name: str, current_year: int,
    max_distance_m: float = None, min_route_fraction: float = None,
) -> list:
    """Street names the route runs along (within max_distance_m of the street polyline), longest first."""
    if not route_points or len(route_points) < 2 or not preset_name:
        return []
    if max_distance_m is None:
        max_distance_m = AI_LINE_NAME_MAX_DISTANCE_M
    if min_route_fraction is None:
        min_route_fraction = AI_LINE_NAME_MIN_ROUTE_FRACTION
    try:
        from map_preset_loader import get_preset_streets_route_runs_along
        streets = get_preset_streets_route_runs_along(
            preset_name, game_map, route_points, current_year=current_year,
            max_distance_m=max_distance_m, min_route_fraction=min_route_fraction,
        )
        if streets:
            return list(streets)
    except Exception:
        pass
    return []


def _line_name_from_street_base(
    base: str, taken: set, used_bases: set, rng: random.Random,
) -> Optional[str]:
    label = _format_street_label(base)
    if not label:
        return None
    suffixes = list(_AI_LINE_ROUTE_SUFFIXES)
    rng.shuffle(suffixes)
    candidates = [f"{label}{suffix}" for suffix in suffixes]
    candidates.extend(_ai_line_name_alternatives(label, is_ferry=False))
    return _ai_pick_unused_line_name(candidates, taken, used_bases)


def _format_street_label(raw: str) -> str:
    s = (raw or '').split('~', 1)[0].replace('_', ' ').strip()
    if not s:
        return ''
    return ' '.join(part.capitalize() for part in s.split())


def _geo_corridor_line_name(
    ops,
    game_map,
    route_points: list,
    current_year: int,
    taken: set,
    rng: random.Random,
) -> Optional[str]:
    """Derive a line name from a street the route actually runs along (not just the centroid)."""
    if not route_points or len(route_points) < 2 or not game_map:
        return None
    preset_name = getattr(game_map, "map_preset_name", None)
    if not preset_name:
        return None
    route_streets = _route_dominant_street_names(game_map, route_points, preset_name, current_year)
    if not route_streets:
        return None
    base = route_streets[0]
    s = _format_street_label(str(base).strip())
    if not s:
        return None
    return _ai_pick_unused_line_name(_ai_line_name_alternatives(s, is_ferry=False), taken, None)


def _ai_place_line_name(ops, game_map, route_points: list, current_year: int, taken: set,
                        used_bases: set, rng: random.Random) -> Optional[str]:
    """A line named after the places at its ends ("Northside–Riverside Line"), else after a street it
    runs along; None when it has neither or they are all taken."""
    preset_name = getattr(game_map, "map_preset_name", None) if game_map else None
    if not preset_name or not route_points or len(route_points) < 2:
        return None
    try:
        from geo_naming import line_area_name_candidates
        for candidate in line_area_name_candidates(game_map, route_points):
            if candidate not in taken and _line_name_base_key(candidate) not in used_bases:
                return candidate
    except Exception:
        pass
    streets = _route_dominant_street_names(game_map, route_points, preset_name, current_year)
    for street in streets:
        name = _line_name_from_street_base(street, taken, used_bases, rng)
        if name:
            return name
    try:
        from game_presets import AI_STATION_STREET_NAME_MAX_DISTANCE_M
        from map_preset_loader import get_preset_geo_feature_name_for_line_naming
        for pt in (route_points[0], route_points[-1]):
            street = get_preset_geo_feature_name_for_line_naming(
                preset_name, game_map, float(pt[0]), float(pt[1]), current_year=current_year,
                max_distance_m=AI_STATION_STREET_NAME_MAX_DISTANCE_M)
            name = _line_name_from_street_base(street, taken, used_bases, rng) if street else None
            if name:
                return name
    except Exception:
        pass
    name = _geo_corridor_line_name(ops, game_map, route_points, current_year, taken, rng)
    return name if name and _line_name_base_key(name) not in used_bases else None


def _generate_ai_line_name(
    player,
    rng: random.Random,
    preferred_name: Optional[str] = None,
    ops=None,
    route_points: list = None,
    current_year: int = None,
    kind: Optional[str] = None,
) -> str:
    """A name for a new AI line in the company's own naming scheme, which no other AI company uses
    (ai_line_names). Names are unique across the game (existing lines + build queue)."""
    from ai_line_names import COMPANY, PLACES, name_at, naming_scheme
    if preferred_name and preferred_name.strip():
        return preferred_name.strip()
    taken = _ai_collect_taken_line_names(ops) if ops else set()
    used_bases = {_line_name_base_key(n) for n in (*taken, *(player.get_line_names() or []))}
    cy = int(current_year if current_year is not None else (ops.get_year() if ops else _game_start_year(ops)))
    if kind is None and _AI_TURN_SPECIALTY is not None and ops is not None:
        from ai_specialties import build_mode
        try:
            mode = build_mode(_AI_TURN_SPECIALTY, bool(ops.bus_lines_available(cy)))
        except Exception:
            mode = None
        kind = mode if mode in ('bus', 'ferry') else None
    scheme = naming_scheme(ops.get_game() if ops else None, player)
    if scheme == PLACES:
        name = _ai_place_line_name(ops, ops.get_map() if ops else None, route_points, cy, taken, used_bases, rng)
        if name:
            return name
        scheme = COMPANY
    for n in range(100000):
        name = name_at(scheme, n, kind, getattr(player, 'name', '') or 'Company')
        if name not in taken and _line_name_base_key(name) not in used_bases:
            return name


def _ai_segment_qualifies_as_ferry(p1, p2, game_map, preset_name: str) -> bool:
    """True when a segment may be built as a ferry (near water endpoints, interior mostly water)."""
    if not preset_name:
        return False
    try:
        from map_preset_loader import preset_has_water_areas
        if not preset_has_water_areas(preset_name):
            return False
    except Exception:
        return False
    from operations import _ferry_point_near_water, _ferry_segment_near_water
    x1, y1 = float(p1[0]), float(p1[1])
    x2, y2 = float(p2[0]), float(p2[1])
    try:
        if not _ferry_point_near_water(game_map, x1, y1):
            return False
        if not _ferry_point_near_water(game_map, x2, y2):
            return False
        return _ferry_segment_near_water(game_map, x1, y1, x2, y2)
    except Exception:
        return False


def _segment_in_water(x1: float, y1: float, x2: float, y2: float, game_map, preset_name: str) -> bool:
    """True if the segment from (x1,y1) to (x2,y2) is in water. Used to avoid street-level on water."""
    if not preset_name:
        return False
    from map_preset_loader import preset_has_water_areas, preset_is_point_in_water
    if not preset_has_water_areas(preset_name):
        return False
    # Check endpoints and midpoint. Use preset with skip_osm=True to avoid OSM HTTP calls during AI turns.
    mid_x, mid_y = (x1 + x2) / 2, (y1 + y2) / 2
    return (preset_is_point_in_water(preset_name, x1, y1, game_map, skip_osm=True) or
            preset_is_point_in_water(preset_name, x2, y2, game_map, skip_osm=True) or
            preset_is_point_in_water(preset_name, mid_x, mid_y, game_map, skip_osm=True))


def _get_safe_elevation_levels(points: list, game_map, preset_name: str, base: str = 'street', year: int = None) -> list:
    """Return per-segment elevation levels for an auto-built (AI) railroad.

    A railroad constructor auto-sets a segment to 'underground' whenever it is not
    allowed to be at street level (e.g. crossing open water). This keeps the whole
    line valid without falling back to elevated structures over water. With ``year``, water as
    the game's own price check sees it counts too: one spot they disagreed on would refuse the
    whole route.
    """
    if len(points) < 2:
        return []
    from operations import _route_segment_is_water_crossing, _segment_on_bridge_or_tunnel

    def refused(x1, y1, x2, y2) -> bool:
        return (year is not None and _route_segment_is_water_crossing(game_map, x1, y1, x2, y2, skip_osm=True)
                and not _segment_on_bridge_or_tunnel(game_map, x1, y1, x2, y2, int(year)))
    levels = []
    for i in range(len(points) - 1):
        p1, p2 = points[i], points[i + 1]
        x1, y1 = float(p1[0]), float(p1[1])
        x2, y2 = float(p2[0]), float(p2[1])
        if base == 'street' and (_segment_in_water(x1, y1, x2, y2, game_map, preset_name)
                                 or refused(x1, y1, x2, y2)):
            levels.append('underground')
        else:
            levels.append(base)
    return levels


def _is_first_line_for_player(ops, player, game_map) -> bool:
    """True if player has no lines (built or in queue)."""
    if player.get_line_names():
        return False
    for build in (ops.get_build_queue() if hasattr(ops, 'get_build_queue') else []):
        if build.get('type') == 'line' and build.get('player') == player:
            return False
    return True


def _get_existing_line_routes_for_overlap(ops, game_map, *, refresh: bool = False) -> list:
    """Build list of point lists from existing lines and build queue (for overlap exclusion)."""
    if ops is not None and not refresh:
        cached = getattr(ops, '_ai_existing_routes_cache', None)
        if cached is not None:
            return cached
    routes = []
    raw_lines = game_map.get_lines_by_name() if game_map and hasattr(game_map, 'get_lines_by_name') else None
    map_lines = raw_lines if isinstance(raw_lines, dict) else {}
    for _name, line in map_lines.items():
        r = line.get_route() if hasattr(line, 'get_route') else []
        if len(r) >= 2:
            routes.append(r)
    bq = ops.get_build_queue() if hasattr(ops, 'get_build_queue') else []
    if not isinstance(bq, list):
        bq = []
    # Merge queued segments of the same in-progress line into one polyline so overlap checks stay fast
    # and presets see a sane corridor count (dozens of 2-point chunks made road sampling stall).
    chunks_by_key: dict[tuple, list[tuple[int, list]]] = {}
    for build in bq:
        if build.get('type') != 'line':
            continue
        data = build.get('data') or {}
        pts = data.get('points') or []
        if len(pts) < 2:
            continue
        player = build.get('player')
        name = (data.get('name') or '').strip()
        key = (id(player) if player is not None else 0, name)
        seg_idx = int(data.get('segment_index', 0) or 0)
        chunks_by_key.setdefault(key, []).append((seg_idx, list(pts)))
    for _key, chunks in chunks_by_key.items():
        chunks.sort(key=lambda t: t[0])
        merged: list = []
        for _si, pts in chunks:
            if not merged:
                merged = list(pts)
            else:
                merged.extend(pts[1:])
        if len(merged) >= 2:
            routes.append(merged)
    if ops is not None:
        ops._ai_existing_routes_cache = routes
    return routes


def _segment_near_segment(p1, p2, a, b, tolerance: float = 0.5) -> bool:
    """True if segment (p1,p2) is within tolerance of segment (a,b). Used to avoid building overlapping lines."""
    ax, ay = float(a[0]), float(a[1])
    bx, by = float(b[0]), float(b[1])
    p1x, p1y = float(p1[0]), float(p1[1])
    p2x, p2y = float(p2[0]), float(p2[1])
    # Point-to-segment distance
    def pt_seg(px, py, sx, sy, tx, ty):
        dx, dy = tx - sx, ty - sy
        d2 = dx * dx + dy * dy
        if d2 < 1e-20:
            return math.hypot(px - sx, py - sy)
        t = max(0, min(1, ((px - sx) * dx + (py - sy) * dy) / d2))
        nx, ny = sx + t * dx, sy + t * dy
        return math.hypot(px - nx, py - ny)
    d1 = pt_seg(p1x, p1y, ax, ay, bx, by)
    d2 = pt_seg(p2x, p2y, ax, ay, bx, by)
    d3 = pt_seg(ax, ay, p1x, p1y, p2x, p2y)
    d4 = pt_seg(bx, by, p1x, p1y, p2x, p2y)
    return min(d1, d2, d3, d4) <= tolerance


def _segment_overlaps_existing_routes(
    p1, p2, existing_routes: list, tolerance: float = None, game_map=None,
) -> bool:
    """True if segment (p1,p2) is within tolerance of any segment of any route (so AI should not build there)."""
    if tolerance is None:
        tolerance = _overlap_tolerance_for_map(game_map)
    if not existing_routes:
        return False
    for route in existing_routes:
        for k in range(len(route) - 1):
            a, b = route[k], route[k + 1]
            if _segment_near_segment(p1, p2, a, b, tolerance):
                return True
    return False


def _route_length(points: list) -> float:
    if not points or len(points) < 2:
        return 0.0
    return sum(
        math.hypot(float(points[i + 1][0]) - float(points[i][0]), float(points[i + 1][1]) - float(points[i][1]))
        for i in range(len(points) - 1)
    )


def _decide_ai_rail_service_type(points: list) -> str:
    """Classify rail service to drive station spacing.

    A specialist company's lines get its specialty's service. Otherwise long routes where
    local stops would add heavy dwell time favor express service.
    """
    from ai_specialties import service_type as _specialty_service
    special = _specialty_service(_AI_TURN_SPECIALTY, is_bus=False)
    if special:
        return special
    length = _route_length(points)
    if length >= 3.0:
        return "commuter"
    if length >= 1.7:
        return "express"
    potential_local_stops = max(2, int(length / AI_LOCAL_STOP_SPACING_GRID) + 1)
    if length >= 1.0 and potential_local_stops >= 4:
        return "express"
    return "local"


def _decide_ai_bus_service_type(points: list) -> str:
    """Classify bus service: the company's specialty when it has one, else local vs express by length."""
    from ai_specialties import service_type as _specialty_service
    special = _specialty_service(_AI_TURN_SPECIALTY, is_bus=True)
    if special:
        return special
    length = _route_length(points)
    if length >= 2.2:
        return "express"
    return "local"


def _try_assign_unassigned_ferry_to_line(ops, player, line_name: str) -> bool:
    """Put one of the company's spare boats on a ferry line that has none. True if one was."""
    if not ops or not player or not line_name:
        return False
    from vehicle import Ferry as FerryVessel
    try:
        lines = ops.get_map().get_lines_by_name() or {}
    except Exception:
        return False
    line_obj = lines.get(line_name)
    if not _line_is_ferry(line_obj) or getattr(line_obj, 'vehicles', None):
        return False
    in_service = {id(v) for lob in lines.values() for v in (getattr(lob, 'vehicles', None) or [])}
    for boat in getattr(player, 'ferries', None) or []:
        if isinstance(boat, FerryVessel) and id(boat) not in in_service:
            try:
                _ai_assign_move(ops, player, 'vehicle', vehicle=boat, line_name=line_name)
                return True
            except Exception:
                return False
    return False


def _try_assign_unassigned_bus_to_line(ops, player, line_name: str) -> None:
    """If the player owns unassigned buses, put one on this line so the route can run service."""
    if not ops or not player or not line_name:
        return
    try:
        from line import Bus as BusLine
        from vehicle import Bus as BusVehicle
    except Exception:
        return
    try:
        game_map = ops.get_map() if hasattr(ops, 'get_map') else None
        if not game_map:
            return
        line_obj = (game_map.get_lines_by_name() or {}).get(line_name)
        if not isinstance(line_obj, BusLine):
            return
        if getattr(line_obj, 'vehicles', None):
            return
        buses = getattr(player, 'buses', None) or []
        for bus in buses:
            if not isinstance(bus, BusVehicle):
                continue
            assigned_elsewhere = False
            for _ln, lob in (game_map.get_lines_by_name() or {}).items():
                veh = getattr(lob, 'vehicles', None) or []
                if bus in veh:
                    assigned_elsewhere = True
                    break
            if not assigned_elsewhere:
                _ai_assign_move(ops, player, 'vehicle', vehicle=bus, line_name=line_name)
                return
    except Exception:
        pass


def _line_is_bus(line) -> bool:
    return bool(line and line.__class__.__name__ == "Bus")


def _line_is_ferry(line) -> bool:
    return bool(line and line.__class__.__name__ == "Ferry")


def _get_ai_station_spacing(line_name: str = "", line=None, is_bus_hint: bool = False) -> float:
    """Return minimum spacing between AI-built stations based on service type."""
    is_bus = bool(is_bus_hint or _line_is_bus(line))
    if _line_is_ferry(line):
        # Ferry terminals are sparse by design, but a crossing shorter than that still gets a
        # terminal at each end (ferries are never extended, so it could not grow to fit).
        spacing = AI_COMMUTER_STOP_SPACING_GRID
        route = line.get_route() if line is not None and hasattr(line, 'get_route') else []
        if route and len(route) >= 2:
            spacing = min(spacing, 0.8 * _route_polyline_length(route))
        return spacing
    service = _ai_line_service_type(line_name, line)
    if is_bus and not service:
        service = "local"
    spacing = _ai_spacing_for_service(service, is_bus=is_bus)
    if spacing is not None:
        return spacing
    if line is not None and hasattr(line, "get_route"):
        inferred = _decide_ai_rail_service_type(line.get_route() or [])
        if line_name:
            _AI_LINE_SERVICE_TYPE[line_name] = inferred
        spacing = _ai_spacing_for_service(inferred, is_bus=False)
        if spacing is not None:
            return spacing
    return MIN_STATION_SPACING_GRID


def _player_is_ai(player) -> bool:
    """True only for real AI players (not unittest MagicMock defaults)."""
    return getattr(player, 'is_ai', False) is True


def _player_id_int(player, default: int = 0) -> int:
    try:
        return int(getattr(player, 'player_id', default) or default)
    except (TypeError, ValueError):
        return default


def _ai_planned_endpoint_station_viable(
    ops,
    player,
    game_map,
    x: float,
    y: float,
    line_name: str = None,
    line=None,
    is_bus_hint: bool = False,
    route_points: list = None,
    from_start: bool = True,
) -> bool:
    """True when a legal endpoint station site exists at this line end."""
    del line_name, line, is_bus_hint
    if ops is not None and hasattr(ops, '_ai_resolve_line_endpoint_station_site') and route_points:
        site = ops._ai_resolve_line_endpoint_station_site(
            player, game_map, route_points, from_start=from_start,
        )
        if not site:
            return False
        return math.hypot(float(site[0]) - float(x), float(site[1]) - float(y)) < 0.51
    if not game_map:
        return False
    if ops is not None and hasattr(ops, '_ai_endpoint_station_legal'):
        return ops._ai_endpoint_station_legal(player, game_map, float(x), float(y))
    return _ai_station_point_not_in_water(game_map, x, y)


def _ai_planned_route_endpoints_have_station_sites(
    ops,
    player,
    game_map,
    route_points: list,
    line_name: str = None,
    line=None,
    is_bus_hint: bool = False,
) -> bool:
    """Two viable station sites must exist along the route (not in water)."""
    if ops and hasattr(ops, '_ai_route_has_two_viable_station_sites'):
        return ops._ai_route_has_two_viable_station_sites(
            player, game_map, route_points, is_bus_line=is_bus_hint,
        )
    if not route_points or len(route_points) < 2:
        return False
    p0, p1 = route_points[0], route_points[-1]
    return (
        _ai_planned_endpoint_station_viable(
            ops, player, game_map, float(p0[0]), float(p0[1]), line_name, line, is_bus_hint,
            route_points=route_points, from_start=True,
        )
        and _ai_planned_endpoint_station_viable(
            ops, player, game_map, float(p1[0]), float(p1[1]), line_name, line, is_bus_hint,
            route_points=route_points, from_start=False,
        )
    )


def _ai_station_cost_each(ops) -> int:
    year = 1830
    if ops:
        try:
            year = int(ops.get_year())
        except (TypeError, ValueError):
            year = 1830
    if ops and hasattr(ops, 'calculate_station_cost'):
        try:
            raw = ops.calculate_station_cost(1)
            if isinstance(raw, (int, float)) and not isinstance(raw, bool):
                return max(1, int(raw))
        except Exception:
            pass
    from game_presets import STATION_BASE_COST
    return _inflate_econ(ops, year, STATION_BASE_COST)


def _ai_can_afford_line_with_two_stations(ops, player, line_cost: int) -> bool:
    """True when the player can pay for the line plus two endpoint stations."""
    try:
        money = int(ops.get_player_money(player)) if ops else 0
    except (TypeError, ValueError):
        money = 0
    try:
        lc = int(line_cost)
    except (TypeError, ValueError):
        lc = 0
    station_cost = _ai_station_cost_each(ops)
    return money >= lc + station_cost * 2


def _ai_station_create_ok(result) -> bool:
    if result is None:
        return False
    if isinstance(result, dict) and result.get('success') is False:
        return False
    return True


def _ai_count_line_stations(ops, player, line_name: str) -> int:
    """Built + queued stations serving line_name."""
    count = 0
    game_map = ops.get_map() if ops else None
    if game_map:
        line = (game_map.get_lines_by_name() or {}).get(line_name)
        if line and hasattr(line, 'get_stations'):
            count += len(line.get_stations() or [])
    if ops and hasattr(ops, 'get_build_queue'):
        for build in ops.get_build_queue() or []:
            if build.get('type') != 'station' or build.get('player') != player:
                continue
            data = build.get('data') or {}
            names = data.get('line_names') or data.get('lines') or []
            if line_name in names:
                count += 1
    return count


def _ai_target_initial_station_count(
    route_points: list,
    service_type: str = None,
    is_bus_line: bool = False,
) -> int:
    """Stations to queue when a line first opens (endpoints plus interior stops)."""
    length = _route_length(route_points)
    svc = service_type or "local"
    if svc in ("express", "commuter"):
        return 2
    if svc == "light" and not is_bus_line:   # (a stop every few blocks from the start)
        return max(2, 1 + int(length / float(_ai_spacing_for_service("light", is_bus=False))))
    if is_bus_line and svc == "express":
        return 2
    if length >= 3.0:
        return 4
    if length >= 2.0:
        return 3
    if length >= 1.0:
        return 3
    return 2


def _ai_find_route_station_site(
    ops,
    player,
    game_map,
    route_points: list,
    line_name: str = None,
    line=None,
    is_bus_hint: bool = False,
    exclude_xy: tuple = None,
    exclude_coords: list = None,
):
    """Return (x, y) for a viable station along the route, preferring populated vertices."""
    if not route_points or len(route_points) < 2 or not game_map:
        return None
    line_obj = line
    if line_obj is None and line_name and game_map:
        line_obj = (game_map.get_lines_by_name() or {}).get(line_name)
    min_spacing = _get_ai_station_spacing(line_name=line_name, line=line_obj, is_bus_hint=is_bus_hint)
    all_coords = _get_all_station_coords(game_map, ops)
    excludes = list(exclude_coords or [])
    if exclude_xy is not None:
        excludes.append(exclude_xy)
    best = None
    best_pop = -1
    for pt in route_points:
        x, y = float(pt[0]), float(pt[1])
        too_close = False
        for ex in excludes:
            if math.hypot(x - ex[0], y - ex[1]) < min_spacing:
                too_close = True
                break
        if too_close:
            continue
        if not _ai_planned_endpoint_station_viable(
            ops, player, game_map, x, y, line_name, line_obj, is_bus_hint,
        ):
            continue
        pop = _ai_population_near_point(game_map, x, y)
        if pop > best_pop:
            best_pop = pop
            best = (x, y)
    return best


def _ai_even_stop_site(ops, player, game_map, route_points: list, stops: int, taken: list):
    """The next free place of ``stops`` spread evenly along a street car line's route (its two ends
    included), clear of the ``taken`` ones; None when all are taken."""
    length = _route_polyline_length(route_points)
    if stops < 3 or length <= 0:
        return None
    clear = 0.6 * length / (stops - 1)
    for k in range(1, stops - 1):
        left = length * k / (stops - 1)
        for a, b in zip(route_points, route_points[1:]):
            step = math.hypot(b[0] - a[0], b[1] - a[1])
            if step > 0 and left <= step:
                x = float(a[0]) + (float(b[0]) - float(a[0])) * left / step
                y = float(a[1]) + (float(b[1]) - float(a[1])) * left / step
                if (all(math.hypot(x - t[0], y - t[1]) >= clear for t in taken)
                        and _ai_planned_endpoint_station_viable(ops, player, game_map, x, y)):
                    return (x, y)
                break
            left -= step
    return None


def _ai_open_line_with_two_stations(
    ops,
    player,
    line_name: str,
    route_points: list,
    is_bus_line: bool = False,
    service_type: str = None,
    is_ferry_line: bool = False,
) -> bool:
    """Queue endpoint stations at both line ends, then optional interior stops. Requires two endpoints."""
    if service_type and line_name and not _ai_line_service_type(line_name):
        _ai_record_line_service_type(ops, line_name, service_type)  # stations are named by it
    placed = _add_ai_endpoint_stations(
        ops, player, line_name, route_points, is_bus_line=is_bus_line, service_type=service_type,
        is_ferry_line=is_ferry_line,
    )
    if placed < 2 and _ai_count_line_stations(ops, player, line_name) < 2:
        return False
    target = _ai_target_initial_station_count(
        route_points, service_type=service_type, is_bus_line=is_bus_line,
    )
    if placed >= target or _ai_count_line_stations(ops, player, line_name) >= target:
        return True
    game_map = _ops_resolve_game_map(ops)
    exclude_coords = []
    if game_map and hasattr(game_map, 'stations'):
        for st in game_map.stations or []:
            if line_name in (getattr(st, 'line_names', None) or []):
                exclude_coords.append((float(getattr(st, 'x', 0)), float(getattr(st, 'y', 0))))
    if ops and hasattr(ops, 'get_build_queue'):
        for build in ops.get_build_queue() or []:
            if build.get('type') != 'station' or build.get('player') != player:
                continue
            data = build.get('data') or {}
            if line_name in (data.get('line_names') or []):
                exclude_coords.append((float(data.get('x', 0)), float(data.get('y', 0))))
    station_ordinal = len(exclude_coords) + 1
    while _ai_count_line_stations(ops, player, line_name) < target:
        if ops.get_player_money(player) < _ai_station_cost_each(ops):
            break
        if service_type == 'light' and not is_bus_line:
            interior = _ai_even_stop_site(ops, player, game_map, route_points, target, exclude_coords)
        else:
            interior = _ai_find_route_station_site(
                ops, player, game_map, route_points, line_name=line_name,
                is_bus_hint=is_bus_line, exclude_coords=exclude_coords,
            )
        if not interior:
            break
        cy = ops.get_year() if ops else 1830
        name = _ai_resolve_unique_station_name(
            ops, player,
            _generate_ai_station_name(
                ops, game_map, interior[0], interior[1], cy,
                line_name=line_name, station_ordinal=station_ordinal,
            ),
            x=float(interior[0]), y=float(interior[1]), line_name=line_name,
        )
        try:
            r = _ai_submit_build(ops, player, 'create_station', station_name=name, x=interior[0], y=interior[1], line_names=[line_name])
            if _ai_station_create_ok(r):
                placed += 1
                exclude_coords.append(interior)
                station_ordinal += 1
            else:
                break
        except Exception:
            break
    return placed >= 2 or _ai_count_line_stations(ops, player, line_name) >= 2


def _add_ai_extension_station(ops, player, line_name: str, additional_points: list, extend_from_end: bool) -> None:
    """Add a station at the tip of an extension so the extended line can earn (two endpoints).
    No-op if can't afford or tip too close to existing station. Route includes pending extensions so tip is on line."""
    if not additional_points or len(additional_points) < 2:
        return
    tip = additional_points[-1]  # click order: the last point is the new tip at either end
    tx, ty = float(tip[0]), float(tip[1])
    money = ops.get_player_money(player)
    year = ops.get_year() if ops else 1830
    if money < _inflate_econ(ops, year, 500):
        return
    game_map = _ops_resolve_game_map(ops)
    if game_map and not _ai_station_point_not_in_water(game_map, tx, ty):
        return
    raw_ml = game_map.get_lines_by_name() if game_map and hasattr(game_map, "get_lines_by_name") else None
    map_lines = raw_ml if isinstance(raw_ml, dict) else {}
    line_obj = map_lines.get(line_name) if map_lines else None
    min_spacing = _get_ai_station_spacing(line_name=line_name, line=line_obj)
    if game_map and _ai_population_near_point(game_map, tx, ty) <= 0:
        return
    all_coords = _get_all_station_coords(game_map) if game_map else []
    for sx, sy in all_coords:
        if math.hypot(tx - sx, ty - sy) < min_spacing:
            return
    current_year = ops.get_year() if ops else 1830
    name = _generate_ai_station_name(ops, game_map, tx, ty, current_year, line_name=line_name)
    try:
        ops.add_station_to_line_at_point(player, line_name, name, tx, ty)
    except Exception:
        pass


def _add_ai_endpoint_stations(ops, player, line_name: str, road_points: list, is_bus_line: bool = False, service_type: str = None,
                              is_ferry_line: bool = False) -> int:
    """Queue a station at each line end (legal rules only). Returns 0–2. A ferry's two terminals
    may stand as close as its crossing is short (see _get_ai_station_spacing), also while the
    line is still being built."""
    if not road_points or len(road_points) < 2:
        return 0
    game_map = _ops_resolve_game_map(ops)
    if service_type:
        _ai_record_line_service_type(ops, line_name, service_type)
    station_cost = _ai_station_cost_each(ops)
    if ops.get_player_money(player) < station_cost * 2:
        return 0
    if ops is not None and hasattr(ops, '_ai_resolve_line_endpoint_station_site'):
        s1 = ops._ai_resolve_line_endpoint_station_site(
            player, game_map, road_points, from_start=True,
        )
        s2 = ops._ai_resolve_line_endpoint_station_site(
            player, game_map, road_points, from_start=False,
        )
    else:
        s1 = (float(road_points[0][0]), float(road_points[0][1]))
        s2 = (float(road_points[-1][0]), float(road_points[-1][1]))
    if not s1 or not s2:
        return 0
    if math.hypot(s2[0] - s1[0], s2[1] - s1[1]) < 1e-6:
        return 0
    raw_ml = game_map.get_lines_by_name() if game_map and hasattr(game_map, "get_lines_by_name") else None
    map_lines = raw_ml if isinstance(raw_ml, dict) else {}
    line_obj = map_lines.get(line_name) if map_lines else None
    min_spacing = _get_ai_station_spacing(line_name=line_name, line=line_obj, is_bus_hint=is_bus_line)
    if is_ferry_line or _line_is_ferry(line_obj):
        min_spacing = min(float(AI_COMMUTER_STOP_SPACING_GRID), 0.8 * _route_polyline_length(road_points))
    if math.hypot(s2[0] - s1[0], s2[1] - s1[1]) < min_spacing:
        return 0
    current_year = ops.get_year() if ops else 1830
    placed = 0
    for ordinal, (x, y) in enumerate((s1, s2), start=1):
        try:
            name = _ai_resolve_unique_station_name(
                ops,
                player,
                _generate_ai_station_name(
                    ops, game_map, x, y, current_year, line_name=line_name, station_ordinal=ordinal,
                ),
                x=float(x), y=float(y), line_name=line_name,
            )
            result = _ai_submit_build(ops, player, 'create_station', station_name=name, x=x, y=y, line_names=[line_name])
            if _ai_station_create_ok(result):
                placed += 1
        except Exception:
            pass
    return placed


def _count_map_stations(game_map, ops=None) -> int:
    count = 0
    try:
        if game_map and hasattr(game_map, "stations") and game_map.stations:
            count += len(game_map.stations)
        if ops and hasattr(ops, "get_build_queue"):
            for b in ops.get_build_queue() or []:
                if b.get("type") == "station":
                    count += 1
    except Exception:
        pass
    return count


def _pick_major_terminal_station_name(
    ops, game_map, x: float, y: float, current_year: int, existing: set, station_ordinal: int = None,
) -> str | None:
    from game_presets import MAJOR_TERMINAL_STATION_NAMES, pick_major_terminal_station_name

    station_count = _count_map_stations(game_map, ops)
    game_seed = _get_game_seed(ops)
    if station_count == 0 and station_ordinal == 1:
        for terminal in MAJOR_TERMINAL_STATION_NAMES:
            if terminal not in existing:
                return terminal
    mix = (
        game_seed
        ^ int(current_year * 997)
        ^ int(round(x * 1000))
        ^ (int(round(y * 1000)) << 7)
        ^ (station_count * 31)
        ^ ((station_ordinal or 0) << 3)
    )
    return pick_major_terminal_station_name(mix, existing)


def _generate_ai_station_name(
    ops,
    game_map,
    x: float,
    y: float,
    current_year: int,
    line_name: str = None,
    station_ordinal: int = None,
) -> str:
    if line_name and ops and hasattr(ops, "find_nearby_transfer_station_name"):
        try:
            transfer_name = ops.find_nearby_transfer_station_name(
                float(x), float(y), [line_name],
            )
            if transfer_name:
                return transfer_name
        except Exception:
            pass

    existing = set()
    try:
        m = game_map or (ops.get_game().get_map() if ops and ops.get_game() else None)
        if m and hasattr(m, "stations") and m.stations:
            for st in m.stations:
                n = getattr(st, "name", None)
                if n:
                    existing.add(str(n))
        if ops and hasattr(ops, "get_build_queue"):
            for b in (ops.get_build_queue() or []):
                if b.get("type") != "station":
                    continue
                data = b.get("data") or {}
                n = data.get("name")
                if n:
                    existing.add(str(n))
    except Exception:
        existing = set()

    preset_name = getattr(game_map, "map_preset_name", None) if game_map else None
    # Commuter rail and ferry stops serve whole towns: name them for the place, not the streets.
    prefer_places = False
    if line_name:
        try:
            line_obj = (game_map.get_lines_by_name() or {}).get(line_name) if game_map else None
        except Exception:
            line_obj = None
        prefer_places = _line_is_ferry(line_obj) or _ai_line_service_type(line_name, line_obj) == "commuter"
    try:
        from map_preset_loader import resolve_geography_station_name
        geo_name = resolve_geography_station_name(
            preset_name,
            x,
            y,
            game_map,
            current_year=current_year,
            line_name=line_name,
            existing_names=existing,
            station_ordinal=station_ordinal,
            prefer_places=prefer_places,
        )
        if geo_name:
            return geo_name
    except Exception:
        pass

    # Maps without street/neighbourhood data: occasional "Union Station"-style terminal names.
    major = _pick_major_terminal_station_name(
        ops, game_map, x, y, current_year, existing, station_ordinal=station_ordinal,
    )
    if major:
        return major

    pop_map = getattr(game_map, "population", None) or {}
    if pop_map:
        ix, iy = int(round(float(x))), int(round(float(y)))
        best_cell = None
        best_d = 1e9
        for dy in range(-5, 6):
            for dx in range(-5, 6):
                cell = (ix + dx, iy + dy)
                pv = int(pop_map.get(cell, 0) or 0)
                if pv <= 0:
                    continue
                d2 = dx * dx + dy * dy
                if d2 < best_d:
                    best_d = d2
                    best_cell = cell
        if best_cell is not None and best_d <= 36:
            hood = f"Junction {best_cell[0]} & {best_cell[1]}"
            picked = _ai_pick_unused_line_name(
                _ai_station_name_alternatives(hood), existing, None,
            )
            if picked:
                return picked

    return _unique_station_fallback(existing, station_ordinal)


def _unique_station_fallback(existing: set, station_ordinal: int = None) -> str:
    bases = ["Station", "Transit Stop", "Platform", "Depot", "Transfer Point", "Waypoint"]
    if station_ordinal is not None:
        bases.insert(0, "Midline Stop")
    for base in bases:
        picked = _ai_pick_unused_line_name(_ai_station_name_alternatives(base), existing, None)
        if picked:
            return picked
    return "Waypoint"


def _ai_resolve_build_population_points(
    game_map,
    points_with_pop,
    is_first: bool,
    existing_routes: list,
    player,
    preset,
    *,
    for_osm: bool = False,
) -> list:
    """Top population locations for pair scoring (quadrant spread on first standard-map line)."""
    pop_map = getattr(game_map, 'population', None) or {}
    max_cand = _MAX_OSM_BUILD_CANDIDATES if for_osm else _MAX_BUILD_CANDIDATES
    w, h = _map_width_height(game_map)
    if points_with_pop is None and pop_map:
        use_osm_roads = bool(preset and hasattr(preset, 'get_road_segment_points_for_ai'))
        if use_osm_roads or for_osm or not is_first:
            points_with_pop = _get_population_points_sorted_by_population(
                game_map, max_points=max_cand,
            )
        else:
            deleted = getattr(game_map, '_deleted_population_points', set()) or set()
            by_quad = [[] for _ in range(4)]
            for (x, y), pop in (pop_map or {}).items():
                if pop <= 0 or (x, y) in deleted:
                    continue
                q = (0 if x < w / 2 else 1) + (0 if y < h / 2 else 2)
                by_quad[q].append(((x, y), pop))
            for i in range(4):
                by_quad[i].sort(key=lambda p: p[1], reverse=True)
            pid = getattr(player, 'player_id', 0)
            my_q = pid % 4
            points_with_pop = []
            points_with_pop.extend(by_quad[my_q][:24])
            for q in range(4):
                if q != my_q:
                    points_with_pop.extend(by_quad[q][:8])
            if len(points_with_pop) < 2:
                points_with_pop = _get_population_points_sorted_by_population(game_map, max_points=24)
    if points_with_pop is None:
        points_with_pop = _get_population_points_sorted_by_population(game_map, max_points=max_cand)
    elif not existing_routes:
        points_with_pop = points_with_pop[:min(max_cand, len(points_with_pop))]
    return points_with_pop or []


def _ai_route_overlaps_existing(route: list, existing_routes: list, game_map) -> bool:
    """True when the route runs along existing lines: more than AI_ROUTE_MAX_SHARED_SHARE of
    its length lies near one. Crossing a line (streets meet at one point) is allowed, so a
    crowded map still has room for new lines."""
    if not route or len(route) < 2 or not existing_routes:
        return False
    from game_presets import AI_ROUTE_MAX_SHARED_SHARE
    limit = float(_AI_TURN_OVERLAP_SHARE if _AI_TURN_OVERLAP_SHARE is not None else AI_ROUTE_MAX_SHARED_SHARE)
    if limit >= 1.0:
        return False
    return _ai_shared_share(route, existing_routes, game_map) > limit


def _ai_shared_share(route: list, existing_routes: list, game_map) -> float:
    """Share of the route's length that runs along other lines, from points every 40 m or so: a
    crossing counts only as the few metres it is."""
    import numpy as np
    tolerance = float(_overlap_tolerance_for_map(game_map))
    pts = np.array([(float(p[0]), float(p[1])) for p in route])
    lo, hi = pts.min(axis=0) - tolerance, pts.max(axis=0) + tolerance
    segs = [np.array([(float(p[0]), float(p[1])) for p in other]) for other in existing_routes if other and len(other) > 1]
    segs = [np.hstack([other[:-1], other[1:]]) for other in segs]
    segs = np.concatenate(segs) if segs else np.zeros((0, 4))
    near = ((np.minimum(segs[:, 0], segs[:, 2]) <= hi[0]) & (np.maximum(segs[:, 0], segs[:, 2]) >= lo[0])
            & (np.minimum(segs[:, 1], segs[:, 3]) <= hi[1]) & (np.maximum(segs[:, 1], segs[:, 3]) >= lo[1]))
    segs = segs[near]
    steps = np.hypot(*np.diff(pts, axis=0).T)
    total = float(steps.sum())
    if total <= 0 or not len(segs):
        return 0.0
    n = max(2, min(1500, int(math.ceil(total / 0.04))))
    along = (np.arange(n) + 0.5) * total / n
    reached = np.concatenate(([0.0], np.cumsum(steps)))
    xs, ys = np.interp(along, reached, pts[:, 0]), np.interp(along, reached, pts[:, 1])
    ax, ay, dx, dy = segs[:, 0], segs[:, 1], segs[:, 2] - segs[:, 0], segs[:, 3] - segs[:, 1]
    where = ((xs[:, None] - ax) * dx + (ys[:, None] - ay) * dy) / np.maximum(dx * dx + dy * dy, 1e-12)
    where = np.clip(where, 0.0, 1.0)
    away = np.hypot(xs[:, None] - (ax + where * dx), ys[:, None] - (ay + where * dy)).min(axis=1)
    return float((away <= tolerance).mean())


def _ai_osm_pair_route_passes_detour_check(route_points: list, *, mandatory_opener: bool = False) -> bool:
    """True when a street route is not a straight chord shortcut (relaxed for OSM street paths)."""
    if not route_points or len(route_points) < 3:
        return False
    ratio = _ai_route_street_detour_ratio(route_points)
    if ratio > 1.04:
        return True
    if mandatory_opener and ratio > 1.001:
        return True
    return False


def _ai_rank_population_anchor_pairs(
    game_map,
    candidates: list,
    min_dist: float,
    spendable: int,
    current_year: int,
    gsy: int,
    payback_years: float,
    first_game_year: bool,
    early_growth_build: bool,
    preset_name: str,
    ops,
    existing_routes: list,
    rng: random.Random,
    player=None,
    *,
    osm_street_cost: bool = False,
    relaxed: bool = False,
) -> list:
    """Return (score, p1, p2, pop1, pop2) sorted for build attempts (no street routing)."""
    from map_preset_loader import preset_has_water_areas
    from operations import _ai_land_straight_limit_applies, _ai_land_straight_segment_exceeds_limit

    unit_mult = 1.5 if osm_street_cost else 1.0
    base_unit = _OSM_ROAD_UNIT_COST if osm_street_cost else 150
    length_mult = 1.15 if osm_street_cost else 1.0
    pairs = []
    pair_indices = [
        (i, j) for i in range(len(candidates)) for j in range(i + 1, len(candidates))
    ]
    if osm_street_cost:
        rng.shuffle(pair_indices)
    for i, j in pair_indices:
        if ops is not None and _ai_turn_time_exceeded(ops):
            break
        (p1, pop1) = candidates[i]
        (p2, pop2) = candidates[j]
        if pop1 <= 0 or pop2 <= 0:
            continue
        dist = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
        if dist < min_dist:
            continue
        if not osm_street_cost and _ai_land_straight_limit_applies(game_map) and _ai_land_straight_segment_exceeds_limit(
            game_map, float(p1[0]), float(p1[1]), float(p2[0]), float(p2[1]), planning_only=True,
        ):
            continue
        if preset_name and preset_has_water_areas(preset_name) and not osm_street_cost:
            if _straight_line_crosses_land(p1, p2, game_map, preset_name):
                continue
        score_dist = dist * length_mult
        est_cost = max(15, int(base_unit * score_dist * unit_mult))
        if est_cost > spendable:
            continue
        if existing_routes and not osm_street_cost and _segment_overlaps_existing_routes(
            p1, p2, existing_routes, game_map=game_map,
        ):
            continue
        est_profit = _estimate_line_profit(
            pop1, pop2, score_dist, est_cost, current_year, game_start_year=gsy,
            ops=ops, route_points=[p1, p2], existing_routes=existing_routes, player=player,
        )
        if not relaxed:
            if est_profit <= 0 and not first_game_year:
                if est_profit < -max(1200, est_cost // 4):
                    continue
            if not first_game_year and est_profit < 0 and est_profit * payback_years < est_cost * 2:
                continue
        if early_growth_build:
            noise = rng.uniform(-0.2, 0.2) * max(1, abs(est_profit))
        else:
            noise = rng.uniform(-0.8, 0.8) * max(1, abs(est_profit))
        pairs.append((est_profit + noise, p1, p2, pop1, pop2))
    pairs.sort(key=lambda x: -x[0])
    return pairs


# Open water this wide (grid units) between two places keeps a line without ferries from joining them.
AI_OPEN_WATER_GRID = 0.4


def _ai_open_water_between(game_map, p1, p2) -> bool:
    """True when the straight way from p1 to p2 crosses open water (a river or bay, not a creek)."""
    from ai_street_router import _water_checker
    try:
        in_water = _water_checker(game_map)
    except Exception:
        return False
    if in_water is None:
        return False
    steps = max(1, int(math.dist(p1, p2) / 0.1))
    run = 0
    for i in range(steps + 1):
        x, y = p1[0] + (p2[0] - p1[0]) * i / steps, p1[1] + (p2[1] - p1[1]) * i / steps
        run = run + 1 if in_water(x, y) else 0
        if run * 0.1 > AI_OPEN_WATER_GRID:
            return True
    return False


def _ai_collect_scored_population_pairs(
    game_map,
    candidates: list,
    min_dist: float,
    spendable: int,
    current_year: int,
    gsy: int,
    payback_years: float,
    first_game_year: bool,
    early_growth_build: bool,
    preset_name: str,
    ops,
    existing_routes: list,
    rng: random.Random,
    min_pop_for_build: int,
    used_sections: set,
    my_section: tuple,
    player=None,
    *,
    osm_street_cost: bool = False,
    relaxed: bool = False,
    section_spread: bool = True,
    max_dist: float = None,
    across_water: bool = True,
    judged_only: bool = False,
) -> list:
    """Return (score, p1, p2, pop1, pop2) sorted for build attempts (``judged_only``: just those the
    trip matrix expects to pay, the scores being its yearly profits; places further apart than
    ``max_dist``, or with open water between them unless ``across_water``, are left out: the
    company could not join them with one line)."""
    from map_preset_loader import preset_has_water_areas
    from operations import _ai_land_straight_limit_applies, _ai_land_straight_segment_exceeds_limit

    unit_mult = 1.5 if osm_street_cost else 1.0
    base_unit = _OSM_ROAD_UNIT_COST if osm_street_cost else 150
    pairs = []
    pair_indices = [
        (i, j) for i in range(len(candidates)) for j in range(i + 1, len(candidates))
    ]
    if osm_street_cost:
        rng.shuffle(pair_indices)
        if max_dist is not None:
            pair_indices = [
                (i, j) for i, j in pair_indices
                if min_dist <= math.dist(candidates[i][0], candidates[j][0]) <= max_dist
            ]
        pair_indices = pair_indices[:36]
    for i, j in pair_indices:
        (p1, pop1) = candidates[i]
        (p2, pop2) = candidates[j]
        if pop1 <= 0 or pop2 <= 0:
            continue
        dist = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
        if dist < min_dist:
            continue
        if not osm_street_cost and _ai_land_straight_limit_applies(game_map) and _ai_land_straight_segment_exceeds_limit(
            game_map, float(p1[0]), float(p1[1]), float(p2[0]), float(p2[1]), planning_only=True,
        ):
            continue
        if preset_name and preset_has_water_areas(preset_name) and not osm_street_cost:
            if _straight_line_crosses_land(p1, p2, game_map, preset_name):
                continue
        est_cost = max(15, int(base_unit * dist * unit_mult))
        if est_cost > spendable:
            continue
        if not across_water and _ai_open_water_between(game_map, p1, p2):
            continue
        # (On street maps the route itself is checked once it is known: it need not run where the
        # straight line between the two places does.)
        if existing_routes and not osm_street_cost and _ai_route_overlaps_existing(
            [p1, p2], existing_routes, game_map,
        ):
            continue
        score_dist = dist * (1.15 if osm_street_cost else 1.0)
        # Cheap first pass (population formula); the best few are re-scored with the trip
        # matrix below (it is too slow to run on every pair).
        est_profit = _estimate_line_profit(
            pop1, pop2, score_dist, est_cost, current_year, game_start_year=gsy,
            ops=ops, route_points=None, existing_routes=existing_routes,
            player=player,
        )
        if not relaxed:
            if est_profit <= 0 and not first_game_year:
                if est_profit < -max(1200, est_cost // 4):
                    continue
            if not first_game_year and est_profit < 0 and est_profit * payback_years < est_cost * 2:
                continue
        if early_growth_build:
            noise = rng.uniform(-0.2, 0.2) * max(1, abs(est_profit))
        else:
            noise = rng.uniform(-0.8, 0.8) * max(1, abs(est_profit))
        pairs.append((est_profit + noise, p1, p2, pop1, pop2, est_cost, score_dist))

    # Shortlist: the best few by the cheap score get the trip-matrix estimate (the same one the
    # real ridership uses) and go first, best first; the rest keep their cheap order behind them.
    from game_presets import AI_MATRIX_SHORTLIST
    pairs.sort(key=lambda x: -x[0])
    if osm_street_cost and len(pairs) > int(AI_MATRIX_SHORTLIST):
        # (The population formula favours short lines between crowded places, which other lines
        # already serve: half the shortlist is the longest of the others.)
        half = int(AI_MATRIX_SHORTLIST) // (4 if judged_only else 2)
        others = sorted(pairs[half:], key=lambda x: -x[6])
        pairs = pairs[:half] + others
    shortlisted = []
    for score, p1, p2, pop1, pop2, est_cost, score_dist in pairs[:int(AI_MATRIX_SHORTLIST)]:
        est_profit = _estimate_line_profit(
            pop1, pop2, score_dist, est_cost, current_year, game_start_year=gsy,
            ops=ops, route_points=[p1, p2], existing_routes=existing_routes, player=player,
        )
        if not relaxed:
            if est_profit <= 0 and not first_game_year and est_profit < -max(1200, est_cost // 4):
                continue
            if not first_game_year and est_profit < 0 and est_profit * payback_years < est_cost * 2:
                continue
        shortlisted.append((est_profit, p1, p2, pop1, pop2))
    shortlisted.sort(key=lambda x: -x[0])
    if judged_only:
        return [pair for pair in shortlisted if pair[0] > 0]
    rest = [(score, p1, p2, pop1, pop2) for score, p1, p2, pop1, pop2, _c, _d in pairs[int(AI_MATRIX_SHORTLIST):]]
    pairs = shortlisted + rest
    keep_order = len(shortlisted)

    if section_spread:
        def _pair_section_used(s_p1_p2):
            _, p1, p2, _, _ = s_p1_p2
            mx = (p1[0] + p2[0]) / 2
            my = (p1[1] + p2[1]) / 2
            return point_to_section(game_map, mx, my) in used_sections

        def _pair_in_my_section(s_p1_p2):
            _, p1, p2, _, _ = s_p1_p2
            mx = (p1[0] + p2[0]) / 2
            my = (p1[1] + p2[1]) / 2
            return point_to_section(game_map, mx, my) == my_section

        def _sort_key(x):
            in_my = _pair_in_my_section(x)
            used = _pair_section_used(x)
            return (-x[0], 0 if in_my else 1, 1 if used else 0)

        # (Matrix-scored shortlist and cheap-scored rest are on different scales: each sorted
        # on its own, the shortlist first.)
        groups = [pairs[:keep_order], pairs[keep_order:]]
        if existing_routes and pairs:
            def _clear(group):
                return [t for t in group
                        if not _segment_overlaps_existing_routes(t[1], t[2], existing_routes, game_map=game_map)]
            cleared = [_clear(g) for g in groups]
            if any(cleared):
                groups = cleared
        pairs = sorted(groups[0], key=_sort_key) + sorted(groups[1], key=_sort_key)
    else:
        head = sorted(pairs[:keep_order], key=lambda x: -x[0])
        tail = sorted(pairs[keep_order:], key=lambda x: -x[0])
        pairs = head + tail
    return pairs


# A new line's end this close to an existing station (any company's) connects to that line.
AI_CONNECTION_RADIUS_GRID = 0.5


def _ai_station_anchor_candidates(game_map, ops, rng, min_pop: int, count: int = 4) -> list:
    """A few existing stations (any company's) as line-end candidates, so new lines can connect."""
    try:
        stations = _get_all_station_coords(game_map, ops)
    except Exception:
        return []
    out = []
    for sx, sy in rng.sample(stations, min(count, len(stations))) if stations else []:
        pop = _ai_population_at_anchor(game_map, sx, sy)
        if pop >= max(1, int(min_pop)):
            out.append(((float(sx), float(sy)), int(pop)))
    return out


def _ai_prefer_connected_pairs(pairs: list, game_map, ops=None) -> list:
    """Order candidate endpoint pairs so lines that connect to existing lines come first.

    Pairs with both ends next to an existing station go first, then one end, then none; the
    order within each group is kept (so profit ranking and randomness still apply).
    """
    if not pairs or game_map is None:
        return pairs
    try:
        stations = _get_all_station_coords(game_map, ops)
    except Exception:
        stations = []
    if not stations:
        return pairs
    r2 = AI_CONNECTION_RADIUS_GRID * AI_CONNECTION_RADIUS_GRID

    def connected(pt) -> int:
        x, y = float(pt[0]), float(pt[1])
        return int(any((sx - x) ** 2 + (sy - y) ** 2 <= r2 for sx, sy in stations))

    return sorted(pairs, key=lambda pr: -(connected(pr[1]) + connected(pr[2])))


def _try_build_osm_line_from_population_pairs(
    ops,
    player,
    game_map,
    spendable: int,
    current_year: int,
    points_with_pop: list = None,
    rng: random.Random = None,
    existing_routes: list = None,
    preset=None,
    *,
    relaxed: bool = False,
) -> Optional[dict]:
    """OSM/street maps: score population endpoint pairs, then street-route between top pairs."""
    from map_preset_loader import load_map_preset, preset_has_water_areas
    from operations import _ai_land_straight_limit_applies, _ai_route_has_overlong_land_straight_segment, _ai_route_off_street_cost_multiplier

    if not ai_capital_spending_allowed_vs_idle(ops, player, spendable):
        return None
    rng = rng or random.Random()
    gsy = _game_start_year(ops)
    first_game_year = _is_first_game_year(ops, current_year)
    early_growth_build = _years_from_game_start(ops, current_year) < AI_EARLY_GROWTH_YEARS
    post_bootstrap_build = _years_from_game_start(ops, current_year) > AI_BOOTSTRAP_TURNS
    if post_bootstrap_build:
        payback_years = AI_SUSTAINED_PROFIT_PAYBACK_YEARS
    elif early_growth_build:
        payback_years = AI_EARLY_PAYBACK_YEARS
    else:
        payback_years = 10
    if existing_routes is None:
        existing_routes = _get_existing_line_routes_for_overlap(ops, game_map)
    game = ops.get_game() if ops else None
    min_pop_for_build = _ai_min_population(ops)  # endpoints always come from the qualifying points
    is_first = _is_first_line_for_player(ops, player, game_map)
    mandatory_opener = bool(relaxed or (first_game_year and is_first))
    min_line_length = max(
        MIN_FIRST_LINE_LENGTH_GRID if is_first else MIN_LINE_LENGTH_GRID,
        AI_LOCAL_STOP_SPACING_GRID,
    )
    preset_name = getattr(game_map, 'map_preset_name', None)
    if preset is None and preset_name:
        preset = load_map_preset(preset_name)
    if not preset or not hasattr(preset, 'get_road_segment_points_for_ai'):
        return None

    if not _ai_osm_street_routing_data_available(game_map, preset_name or ''):
        _ai_note_street_compliance_issue(
            ops, player,
            "OSM street spatial index is not loaded; street pair routing requires road geometry "
            "(run build_road_spatial_index.py).",
        )

    min_len_road = max(MIN_LINE_LENGTH_GRID, AI_LOCAL_STOP_SPACING_GRID + 0.15)
    if mandatory_opener:
        max_len = 25.0
    elif first_game_year and is_first:
        max_len = 8.0
    else:
        max_len = 4.0
    build_mode = _ai_turn_build_mode(ops, current_year)
    # The company's specialty sets how long its lines are (commuter long, light rail short),
    # its first line included: a company opens with a line of its own kind.
    spec_min, spec_max = _ai_turn_length_bounds(game_map, current_year)
    if spec_max is not None:
        max_len = max(float(spec_max), min_len_road + 0.5)
    from ai_specialties import PROFILES as _PROFILES
    if (not is_first and (_AI_MAJOR_PROJECT or _ai_cash_expansion_lines(ops, player) > 0)
            and not (_PROFILES.get(_AI_TURN_SPECIALTY or '') or {}).get('always_short')):
        # Idle cash: longer lines than the specialty's usual ones, out to places with no line yet.
        from ai_specialties import miles_per_grid_unit
        from game_presets import AI_RICH_LINE_MAX_MILES
        max_len = max(max_len, float(AI_RICH_LINE_MAX_MILES) / miles_per_grid_unit(game_map))
    if spec_min is not None:
        min_line_length = max(min_line_length, float(spec_min))
        min_len_road = max(min_len_road, min(float(spec_min), max_len - 0.5))
    prefer_speed = _ai_osm_line_build_prefer_speed(
        ops, existing_routes, first_game_year, is_first,
    )

    pair_candidate_count = _ai_route_candidate_count(ops)

    has_ferry_line = any(
        bool((game_map.get_lines_by_name() or {}).get(ln).__class__.__name__ == "Ferry")
        for ln in (player.get_line_names() or [])
        if (game_map.get_lines_by_name() or {}).get(ln) is not None
    )
    ferry_chance = 0.22 if not has_ferry_line else 0.08
    ferry_company = build_mode == 'ferry'
    if ferry_company:
        ferry_chance = 1.0
    elif build_mode is not None:
        ferry_chance = 0.0  # specialists build only their own kind of line this turn
    if (
        preset_has_water_areas(preset_name or '')
        and (ferry_company or (not is_first and not prefer_speed and not relaxed))
        and not _ai_turn_time_low(ops, 10.0 if ferry_company else 30.0)
        and rng.random() < ferry_chance
    ):
        try:
            ferry_result = _try_build_ferry_line(
                ops, player, game_map, spendable, current_year, points_with_pop,
                rng=rng, existing_routes=existing_routes, preset=preset,
            )
            if ferry_result:
                return ferry_result
        except Exception:
            pass
    if ferry_company:
        # A ferry company builds ferries only, its first line included.
        return None

    if _ai_turn_builds_commuter_rail(build_mode):
        return _try_build_commuter_rail_line(
            ops, player, game_map, current_year, spendable, rng,
            existing_routes=existing_routes, max_len=max_len, min_len=min_len_road,
            profit_check=_AI_OPENER_MUST_PAY or not (is_first and (relaxed or first_game_year)), game_start_year=gsy,
        )

    points_with_pop = _ai_resolve_build_population_points(
        game_map, points_with_pop, is_first, existing_routes, player, preset, for_osm=True,
    ) if not (first_game_year and is_first) else (points_with_pop or [])
    if not (first_game_year and is_first) and len(points_with_pop) < 2:
        return None

    used_sections = get_used_sections_for_first_line(ops, game_map, existing_routes=existing_routes)
    my_section = get_preferred_section_for_player(player, game_map, ops)
    if first_game_year and is_first:
        coach_share = _ai_coach_places_share(game_map, current_year, min_pop_for_build)
        if coach_share is None:
            candidates = _ai_first_turn_population_points(
                ops, player, game_map, min_pop=min_pop_for_build,
            )
        else:   # (coach lines run between the busiest places, not within one of them)
            candidates = _ai_random_population_build_candidates(
                game_map, rng, _MAX_OSM_BUILD_CANDIDATES, min_pop=min_pop_for_build, top_fraction=coach_share)
        if len(candidates) < 2:
            return None
        pairs = _ai_rank_population_anchor_pairs(
            game_map, candidates, min_line_length, spendable, current_year, gsy, payback_years,
            first_game_year, early_growth_build, preset_name or '', ops, existing_routes, rng,
            player, osm_street_cost=True, relaxed=relaxed or first_game_year,
        )
        if coach_share is not None:
            pairs = [pair for pair in pairs if math.dist(pair[1], pair[2]) <= max_len * 0.9]
        # (a bridge or tunnel of its own costs a new company too much)
        on_one_side = [pair for pair in pairs if not _ai_open_water_between(game_map, pair[1], pair[2])]
        pairs = on_one_side if on_one_side or _AI_OPENER_MUST_PAY or coach_share is not None else pairs
        if not pairs:
            return None
        max_attempts = min(_MAX_FIRST_TURN_OSM_PAIR_ROUTE_ATTEMPTS, len(pairs))
    else:
        from ai_specialties import PROFILES as _SPEC_PROFILES
        top_fraction = (_SPEC_PROFILES.get(_AI_TURN_SPECIALTY or '') or {}).get('top_population_fraction')
        top_fraction = _ai_coach_places_share(game_map, current_year, min_pop_for_build) or top_fraction
        # Places are drawn at random until enough good pairs are found, or AI_NEW_LINE_SEARCH_DRAWS
        # draws were made: most pairs would not pay.
        from game_presets import AI_NEW_LINE_ENOUGH_PAIRS, AI_NEW_LINE_SEARCH_DRAWS
        pairs = []
        for _draw in range(AI_NEW_LINE_SEARCH_DRAWS):
            if _draw and (len(pairs) >= AI_NEW_LINE_ENOUGH_PAIRS or _ai_turn_time_low(ops, 3.0)):
                break
            candidates = _ai_random_population_build_candidates(
                game_map, rng, pair_candidate_count, min_pop=min_pop_for_build,
                # (every other draw looks beyond the busiest places: those fill up with lines first)
                top_fraction=max(float(top_fraction), 0.5) if top_fraction and _draw % 2 else top_fraction,
            )
            if len(candidates) < 2:
                break
            candidates = candidates + _ai_station_anchor_candidates(game_map, ops, rng, min_pop_for_build)
            pairs += _ai_collect_scored_population_pairs(
                game_map, candidates, min_line_length, spendable, current_year, gsy, payback_years,
                first_game_year, early_growth_build, preset_name or '', ops, existing_routes, rng,
                min_pop_for_build, used_sections, my_section, player,
                osm_street_cost=True, relaxed=relaxed or first_game_year,
                section_spread=False, max_dist=max_len * 0.9,   # (streets are longer than the straight line)
                # (no bus or street rail line crosses open water: a company's ferries have their own search)
                across_water=build_mode is None and _ai_turn_allows_ferry_lines(ops, player),
                # (a population formula's score and the trip matrix's profit cannot be compared: only the
                # pairs the matrix expects to pay are tried)
                judged_only=not relaxed,
            )
        pairs.sort(key=lambda pair: -pair[0])
        if not pairs:
            return None

        top_n = min(
            int(round((12 if not relaxed else 8) * _ai_line_creation_randomness_factor(ops))),
            len(pairs),
        )
        pairs = pairs[:top_n]   # (best first: companies already differ by the places they drew)
        max_attempts = min(_MAX_OSM_PAIR_ROUTE_ATTEMPTS, len(pairs))
        if existing_routes:
            max_attempts = min(max_attempts, 4)
        redirected, shared = _ai_shared_station_pairs(ops, player, game_map, min_line_length, max_len, rng)
        # (lines out of existing stations go first, so only the ones that would pay)
        redirected, shared = ([
            (a, b) for a, b in group
            if not _ai_turn_time_exceeded(ops) and _estimate_line_profit(
                1, 1, math.dist(a[:2], b[:2]), 0, current_year, game_start_year=gsy, ops=ops,
                route_points=[a[:2], b[:2]], player=player, is_bus=build_mode == 'bus') > 0
        ] for group in (redirected, shared))

        def _osm_pair(a, b):
            pa = _ai_population_near_point(game_map, a[0], a[1])
            pb = _ai_population_near_point(game_map, b[0], b[1])
            return (0.0, a, b, pa, pb)

        pairs = _ai_order_pairs_with_shared_stations(pairs, redirected, shared, _osm_pair, rng)
        max_attempts = min(len(pairs), max_attempts + len(redirected) + (2 if shared else 0))

    if not pairs:
        return None

    road_cost_per_unit = _OSM_ROAD_UNIT_COST
    _ai_give_route_time(ops)
    attempts = overlapped = 0
    pairs = _ai_prefer_connected_pairs(pairs, game_map, ops)
    for score, p1, p2, pop1, pop2 in pairs:
        if attempts >= max_attempts or _ai_turn_time_exceeded(ops):
            break
        attempts += 1
        try:
            road_points = _ai_route_between_points(
                p1, p2, game_map, preset_name or '', current_year, osm_pair_route=True,
                mandatory_opener=mandatory_opener, allow_water=build_mode != 'bus',
            )
        except Exception:
            continue
        if not road_points:
            # Anchors too far apart or not joined by streets: build from p1 toward p2 and
            # end on the reachable populated street point closest to p2.
            road_points = _ai_route_toward_anchor(
                p1, p2, game_map, current_year, min_len_road, min(max_len, 4.0),
            )
            if road_points:
                p2 = road_points[-1]
                pop2 = _ai_population_near_point(game_map, p2[0], p2[1])
        if not road_points or len(road_points) < 3:
            continue
        snapped = _ai_snap_route_endpoints_to_anchors(road_points, p1, p2)
        if not snapped:
            continue
        road_points = snapped
        if not _ai_osm_pair_route_passes_detour_check(road_points, mandatory_opener=mandatory_opener):
            if not _ai_osm_route_passes_build_rules(
                game_map, road_points, current_year, preset_name or '', is_bus_line=False,
                mandatory_opener=mandatory_opener,
            ):
                continue
        beside = None   # (the route along other lines' streets, should no other be found)
        if _ai_route_overlaps_existing(road_points, existing_routes, game_map):
            if not mandatory_opener and _ai_shared_share(road_points, existing_routes, game_map) <= AI_MAX_SHARED_IF_IT_PAYS:
                beside = road_points
            # Along other lines' streets: take other streets between the same places (and do not
            # count this try, so a crowded centre does not use up the search).
            if overlapped < AI_MAX_OVERLAPPED_ROUTES:
                overlapped += 1
                attempts -= 1
            road_points = _ai_route_between_points(
                p1, p2, game_map, preset_name or '', current_year, osm_pair_route=True,
                mandatory_opener=mandatory_opener, allow_water=build_mode != 'bus', avoid_lines=existing_routes,
            )
            road_points = _ai_snap_route_endpoints_to_anchors(road_points, p1, p2) if road_points else None
            if not road_points or len(road_points) < 3 \
                    or _ai_route_overlaps_existing(road_points, existing_routes, game_map):
                if beside is None:
                    continue
                road_points = beside   # (built only if it would pay with those lines' competition)
        total_length = _route_polyline_length(road_points)
        if total_length > max_len:
            trimmed = _osm_trim_polyline_to_max_len(road_points, max_len, min_len_road)
            if not trimmed:
                continue
            road_points = trimmed
            total_length = _route_polyline_length(road_points)
        if total_length < min_len_road:
            continue
        if not _osm_first_turn_endpoints_viable(game_map, p1, p2):
            continue
        try:
            pid = int(getattr(player, 'player_id', 0) or 0)
        except (TypeError, ValueError):
            pid = 0
        mode_roll = ((rng.random() * 13.7 + pid * 0.31 + total_length * 2.1) % 1.0)
        # A bus line can only be served once a bus has been invented.
        if build_mode is not None:
            use_bus = build_mode == 'bus'
        else:
            use_bus = mode_roll < 0.46 and ops.bus_lines_available(current_year)
        from game_presets import BUS_LINE_COST_FRACTION
        bus_cost = max(15, int(total_length * road_cost_per_unit * BUS_LINE_COST_FRACTION * 1.5 * _ai_line_cost_factor(True)))
        rail_cost = max(15, int(total_length * road_cost_per_unit * 1.5 * _ai_line_cost_factor(False)))
        cost = bus_cost if use_bus else rail_cost
        ep_pop1 = _ai_population_at_anchor(game_map, p1[0], p1[1])
        ep_pop2 = _ai_population_at_anchor(game_map, p2[0], p2[1])
        if relaxed or mandatory_opener:
            ep_pop1 = max(ep_pop1, int(pop1))
            ep_pop2 = max(ep_pop2, int(pop2))
        if ep_pop1 <= 0 or ep_pop2 <= 0:
            continue
        est_profit = _estimate_line_profit(
            max(pop1, ep_pop1), max(pop2, ep_pop2), total_length, cost, current_year,
            game_start_year=gsy, ops=ops, route_points=road_points, existing_routes=existing_routes,
            player=player, is_bus=use_bus,
        )
        if _ai_land_straight_limit_applies(game_map) and not mandatory_opener:
            from operations import _ai_route_has_backtracking
            if _ai_route_has_backtracking(road_points, game_map):
                continue
            if _ai_route_has_overlong_land_straight_segment(
                game_map, road_points, skip_osm=True, current_year=current_year, is_bus_line=use_bus,
            ):
                continue
        if mandatory_opener:
            street_cost_mult = 1.0
        else:
            street_cost_mult = _ai_route_off_street_cost_multiplier(
                game_map, road_points, current_year, is_bus_line=use_bus, skip_osm=True,
            )
        effective_cost = max(cost, int(round(cost * street_cost_mult)))
        min_profit = 1 if current_year > gsy + 10 else 0
        planned_fleet = _ai_opening_fleet(ops, player, lambda years: _estimate_line_profit(
            max(pop1, ep_pop1), max(pop2, ep_pop2), total_length, cost, current_year, ops=ops,
            route_points=road_points, player=player, is_bus=use_bus, years_ahead=years)) if est_profit > 0 else 1
        if _AI_OPENER_MUST_PAY:
            profit_ok = est_profit > 0 and est_profit * payback_years >= effective_cost and (
                _ai_opener_losses_affordable(ops, player, effective_cost, lambda years: _estimate_line_profit(
                    max(pop1, ep_pop1), max(pop2, ep_pop2), total_length, cost, current_year, ops=ops,
                    route_points=road_points, player=player, is_bus=use_bus, years_ahead=years)))
        elif mandatory_opener and is_first:
            profit_ok = True   # (a company's first line in the first year: the best there is)
        elif early_growth_build:
            will_net_lose = est_profit * payback_years < effective_cost
            if est_profit <= 0 and est_profit < -max(600, effective_cost // 15):
                will_net_lose = True
            profit_ok = est_profit > min_profit and not will_net_lose
        else:
            will_net_lose = (est_profit <= 0 or est_profit * 10 < effective_cost)
            profit_ok = est_profit > min_profit and not will_net_lose
        if not profit_ok and getattr(ops, '_ai_osm_build_cap_bonus', 0) and est_profit > 0:
            # Cash expansion: a company with idle cash accepts any line expected to make money,
            # repaid over up to AI_CASH_EXPANSION_PAYBACK_YEARS.
            from game_presets import AI_CASH_EXPANSION_PAYBACK_YEARS
            profit_ok = est_profit * AI_CASH_EXPANSION_PAYBACK_YEARS >= effective_cost
        if use_bus and profit_ok and (_AI_OPENER_MUST_PAY or not (mandatory_opener and is_first)):
            from ai_specialties import horse_bus_length_bounds
            from game_presets import AI_HORSE_BUS_MIN_PROFIT
            if (horse_bus_length_bounds(_AI_TURN_SPECIALTY, current_year, game_map)[1] is not None
                    and est_profit < ops.inflate_economic_value(AI_HORSE_BUS_MIN_PROFIT, max_factor=10.0)):
                profit_ok = False
        if effective_cost > spendable or not profit_ok:
            continue
        bus_svc_pre = _decide_ai_bus_service_type(road_points) if use_bus else None
        rail_svc_pre = _decide_ai_rail_service_type(road_points) if not use_bus else None
        lengthened = _ai_ensure_route_supports_two_stations(
            road_points, game_map, preset_name or '', current_year, preset,
            is_bus=use_bus, service_type=bus_svc_pre if use_bus else rail_svc_pre,
            ops=ops, mandatory_opener=mandatory_opener,
        )
        if not lengthened:
            continue
        road_points = lengthened
        if prefer_speed and mandatory_opener:
            prepared = _ai_prepare_osm_route_points(road_points, game_map, min_len_road)
            road_points = prepared if prepared else road_points
        else:
            road_points = _ai_finalize_osm_route_points(
                road_points, game_map, preset_name or '', current_year, min_len_road,
                ops=ops, mandatory_opener=mandatory_opener,
            )
        if not road_points or len(road_points) < 3:
            continue
        if not _ai_osm_pair_route_passes_detour_check(road_points, mandatory_opener=mandatory_opener):
            if not _ai_osm_route_passes_build_rules(
                game_map, road_points, current_year, preset_name or '', is_bus_line=use_bus,
                mandatory_opener=mandatory_opener,
            ):
                continue
        if not _ai_osm_route_passes_build_rules(
            game_map, road_points, current_year, preset_name or '', is_bus_line=use_bus,
            mandatory_opener=mandatory_opener,
        ):
            continue
        if not _ai_route_endpoints_match_pop_anchors(road_points, p1, p2):
            continue
        if not _osm_first_turn_endpoints_viable(game_map, road_points[0], road_points[-1]):
            continue
        if not _ai_planned_route_endpoints_have_station_sites(
            ops, player, game_map, road_points, is_bus_hint=use_bus,
        ):
            continue
        total_length = _route_polyline_length(road_points)
        from game_presets import BUS_LINE_COST_FRACTION
        bus_cost = max(15, int(total_length * road_cost_per_unit * BUS_LINE_COST_FRACTION * 1.5 * _ai_line_cost_factor(True)))
        rail_cost = max(15, int(total_length * road_cost_per_unit * 1.5 * _ai_line_cost_factor(False)))
        cost = bus_cost if use_bus else rail_cost
        if not mandatory_opener:
            street_cost_mult = _ai_route_off_street_cost_multiplier(
                game_map, road_points, current_year, is_bus_line=use_bus, skip_osm=True,
            )
        effective_cost = max(cost, int(round(cost * street_cost_mult)))
        if not use_bus:
            # The game's own price (the one above knows no tunnels), and whether the line still pays it back.
            levels = _get_safe_elevation_levels(road_points, game_map, preset_name, base='street', year=int(ops.get_year()))
            try:
                quote = int(ops.calculate_line_cost(road_points, levels)['cost'])
            except Exception:
                continue
            cost = effective_cost = max(15, int(ops.get_effective_cost_for_player(player, quote)))
            from game_presets import (AI_EARLY_NEAR_YEARS, AI_EARLY_RAIL_LINE_MAX_MONEY_SHARE,
                                      AI_EARLY_RAIL_LINE_SURE_MONEY_SHARE, AI_RESCUE_RAIL_LINE_MAX_MONEY_SHARE,
                                      AI_RESCUE_RAIL_LINE_PAYBACK_YEARS)
            if float(getattr(player, 'last_year_net', 0) or 0) <= 0 and _ai_early_years(ops, player):
                share = cost / max(1.0, float(ops.get_player_money(player)))
                large = share > AI_EARLY_RAIL_LINE_MAX_MONEY_SHARE
                if large and not (share <= AI_RESCUE_RAIL_LINE_MAX_MONEY_SHARE and _ai_all_lines_lose(ops, player)):
                    continue
                years = AI_RESCUE_RAIL_LINE_PAYBACK_YEARS if large else 10
                if share > AI_EARLY_RAIL_LINE_SURE_MONEY_SHARE and years * _estimate_line_profit(
                        max(1, int(pop1)), max(1, int(pop2)), total_length, cost, current_year, ops=ops,
                        route_points=road_points, player=player, is_bus=False, years_ahead=AI_EARLY_NEAR_YEARS) < cost:
                    continue
            if _AI_OPENER_MUST_PAY or not mandatory_opener:
                from game_presets import AI_CASH_EXPANSION_PAYBACK_YEARS
                years = (AI_CASH_EXPANSION_PAYBACK_YEARS if getattr(ops, '_ai_osm_build_cap_bonus', 0)
                         else payback_years if early_growth_build else 10)
                if est_profit * years < effective_cost:
                    continue
        if effective_cost > spendable or not (
                _AI_BUILD_CREDIT or _ai_can_afford_line_with_two_stations(ops, player, effective_cost)):
            continue
        if not _ai_borrow_for_build(ops, player, effective_cost, use_bus, lambda years: _estimate_line_profit(
                max(1, int(pop1)), max(1, int(pop2)), total_length, effective_cost, current_year, ops=ops,
                route_points=road_points, player=player, is_bus=use_bus, years_ahead=years), total_length):
            continue
        line_name = _generate_ai_line_name(
            player, rng, ops=ops, route_points=road_points, current_year=current_year,
            kind='bus' if use_bus else 'rail',
        )
        if preset_name and _ai_route_has_water_crossing(road_points, game_map, preset_name):
            chunks = _ai_split_route_at_water_boundaries(
                road_points, game_map, preset_name, current_year,
            )
            if len(chunks) > 1 and not _ai_turn_allows_ferry_lines(ops, player) and any(
                ch.get('is_ferry') for ch in chunks
            ):
                continue  # this route would need a ferry leg the company may not build yet
            if len(chunks) > 1:
                trimmed = []
                for ch in chunks:
                    if ch.get('is_ferry'):
                        trimmed.append(ch)
                    else:
                        land_pts = _ai_trim_route_endpoints_off_water(
                            ch['points'], game_map, preset_name, for_route_validation=False,
                        )
                        if land_pts and len(land_pts) >= 2:
                            trimmed.append({'points': land_pts, 'is_ferry': False})
                # (a piece that would be a tunnel of its own was not in the price: no separate lines then)
                tunnels = not use_bus and any('underground' in _get_safe_elevation_levels(
                    ch['points'], game_map, preset_name, base='street', year=int(ops.get_year())) for ch in trimmed if not ch['is_ferry'])
                split_result = None if tunnels else _ai_build_route_chunks_as_lines(
                    ops, player, game_map, trimmed, preset_name, current_year, rng,
                    base_line_name=line_name, use_bus=use_bus, use_fast_path=True, budget=cost,
                )
                if split_result:
                    return split_result
        elevation_levels = _get_safe_elevation_levels(road_points, game_map, preset_name, base='street', year=int(ops.get_year()))
        cost_info = {
            'cost': cost, 'length': total_length,
            'points_count': len(road_points), 'elevation_levels': elevation_levels,
        }
        snapshot = _ai_build_snapshot(ops, player)
        try:
            result = _ai_submit_build(ops, player, 'create_line', name=line_name, points=road_points,
                elevation_levels=elevation_levels,
                is_ferry_line=False, is_bus_line=use_bus,
            )
        except ValueError:
            _ai_withdraw_new_builds(ops, player, snapshot)
            continue
        if not result or not result.get('success', True):
            continue
        result['line_name'] = line_name
        result['points'] = _ai_round_route_points(road_points)
        result['cost'] = cost
        if est_profit > 0 and planned_fleet > 1:   # (_ai_run_planned_fleets)
            player._ai_fleet_planned = {**(getattr(player, '_ai_fleet_planned', None) or {}), line_name: planned_fleet}
        try:
            if use_bus:
                bus_svc = bus_svc_pre or _decide_ai_bus_service_type(road_points)
                opened = _ai_open_line_with_two_stations(
                    ops, player, line_name, road_points, is_bus_line=True, service_type=bus_svc,
                )
                if opened:
                    _try_assign_unassigned_bus_to_line(ops, player, line_name)
            else:
                rail_svc = rail_svc_pre or _decide_ai_rail_service_type(road_points)
                opened = _ai_open_line_with_two_stations(
                    ops, player, line_name, road_points, is_bus_line=False, service_type=rail_svc,
                )
            if not opened:
                _ai_withdraw_new_builds(ops, player, snapshot)
                continue
        except Exception:
            _ai_withdraw_new_builds(ops, player, snapshot)
            continue
        return result
    if not pairs:
        _ai_note_street_compliance_issue(
            ops, player,
            "No scored population anchor pairs were available for OSM street routing.",
        )
    elif attempts > 0:
        _ai_note_street_compliance_issue(
            ops, player,
            f"Rejected all {attempts} population-pair street route attempt(s) "
            f"(need OSM street polyline, anchor proximity, and >50% street coverage).",
        )
    return None


AI_COMMUTER_FIRST_POINTS = 6    # points drawn first; every pairing among them is tried
AI_COMMUTER_MORE_POINTS = 2     # further points drawn when no pairing worked
AI_COMMUTER_PAIRS_JUDGED = 16   # pairs of them whose riders are worked out
AI_COMMUTER_MAX_SEARCHES = 12   # route searches per turn (each can take seconds)
AI_COMMUTER_ROUTE_SECONDS = 20.0  # longest search for one commuter route (most take under half)
AI_COMMUTER_RICH_SECONDS = 45.0  # the search of a company with much idle cash (once a turn)
AI_COMMUTER_EASY_LENGTH = 20.0  # (grid) pairs further apart than this count for less
AI_COMMUTER_END_TRIES = 2       # an end no route reached this often is left out for the turn
AI_COMMUTER_RETRY_YEARS = 2     # after a year with no commuter route found, wait this long to search again


def _ai_turn_builds_commuter_rail(build_mode) -> bool:
    """True when this turn's line is a commuter rail line (it may run straight between towns)."""
    from ai_specialties import PROFILES
    profile = PROFILES.get(_AI_TURN_SPECIALTY or '') or {}
    return build_mode == 'rail' and profile.get('mode') == 'rail' and profile.get('service') == 'commuter'


def _ai_commuter_pair_line(
    ops, player, game_map, a: tuple, b: tuple, current_year: int, spendable: int, rng,
    *, existing_routes, max_len: float, min_len: float, profit_check: bool, game_start_year: int,
    route: list = None, payback_years: float = None,
) -> Optional[dict]:
    """Queue a commuter rail line between two endpoints (a and b are (point, population)):
    streets through the towns, straight sections between them (ai_commuter_router), or along
    ``route`` when given. ``payback_years``: instead of AI_EARLY_PAYBACK_YEARS.
    Returns the create result, or None when no compliant, affordable line joins them."""
    from ai_commuter_router import find_ai_commuter_route
    from operations import _ai_route_has_backtracking
    from game_presets import AI_COMMUTER_GROUND_COST_SHARE
    (p1, pop1), (p2, pop2) = a, b
    if route is None:
        budget = max(3.0, min(AI_COMMUTER_ROUTE_SECONDS, _ai_turn_time_remaining(ops) - 3.0))
        try:
            route = find_ai_commuter_route(
                game_map, p1[0], p1[1], p2[0], p2[1], current_year, time_budget_sec=budget * AI_CLOCK_REAL_SECONDS,
            )
        except Exception:
            logger.exception("AI commuter route search failed")
            return None
    if not route or len(route) < 2:
        return None
    from ai_commuter_router import split_at_shores
    route = split_at_shores(game_map, route, current_year)
    total_length = _route_polyline_length(route)
    if total_length < min_len or total_length > max_len * MAX_COMMUTER_ROUTE_STRETCH:
        return None
    if _ai_route_has_backtracking(route, game_map):
        return None
    if existing_routes and _ai_route_overlaps_existing(route, existing_routes, game_map):
        return None
    if not _osm_first_turn_endpoints_viable(game_map, route[0], route[-1]):
        return None
    if not _ai_planned_route_endpoints_have_station_sites(ops, player, game_map, route, is_bus_hint=False):
        return None
    preset_name = getattr(game_map, 'map_preset_name', None) or ''
    # The game's own price, with the straight sections at ground level where that is cheaper.
    try:
        elevation_levels = ops.cheapest_track_levels(
            route, _get_safe_elevation_levels(route, game_map, preset_name, base='street', year=current_year), player,
            ground_share=AI_COMMUTER_GROUND_COST_SHARE)
        cost = ops.get_effective_cost_for_player(player, ops.calculate_line_cost(route, elevation_levels)['cost'])
    except ValueError:
        return None
    if cost > spendable or not (_AI_BUILD_CREDIT or _ai_can_afford_line_with_two_stations(ops, player, cost)):
        return None
    planned_fleet = 1
    if profit_check:
        est_profit = _estimate_line_profit(
            max(1, int(pop1)), max(1, int(pop2)), total_length, cost, current_year,
            game_start_year=game_start_year, ops=ops, route_points=route,
            existing_routes=existing_routes, player=player, is_bus=False,
        )
        from game_presets import AI_EARLY_PAYBACK_YEARS
        if est_profit * (payback_years or AI_EARLY_PAYBACK_YEARS) < cost:
            return None
        planned_fleet = _ai_opening_fleet(ops, player, lambda years: _estimate_line_profit(
            max(1, int(pop1)), max(1, int(pop2)), total_length, cost, current_year, ops=ops,
            route_points=route, player=player, is_bus=False, years_ahead=years))
        if _AI_OPENER_MUST_PAY and not _ai_opener_losses_affordable(ops, player, cost, lambda years: _estimate_line_profit(
                max(1, int(pop1)), max(1, int(pop2)), total_length, cost, current_year, ops=ops,
                route_points=route, player=player, is_bus=False, years_ahead=years)):
            return None
    if not _ai_borrow_for_build(ops, player, cost, False, lambda years: _estimate_line_profit(
            max(1, int(pop1)), max(1, int(pop2)), total_length, cost, current_year, ops=ops,
            route_points=route, player=player, is_bus=False, years_ahead=years), total_length):
        return None
    line_name = _generate_ai_line_name(player, rng, ops=ops, route_points=route, current_year=current_year)
    cost_info = {
        'cost': cost, 'length': total_length,
        'points_count': len(route), 'elevation_levels': elevation_levels,
    }
    snapshot = _ai_build_snapshot(ops, player)
    try:
        result = _ai_submit_build(ops, player, 'create_line', name=line_name, points=route, elevation_levels=elevation_levels,
            is_ferry_line=False, is_bus_line=False, commuter_rail=True,
        )
    except ValueError:
        _ai_withdraw_new_builds(ops, player, snapshot)
        return None
    if not result or not result.get('success', True):
        return None
    result['line_name'] = line_name
    result['points'] = _ai_round_route_points(route)
    result['cost'] = cost
    if planned_fleet > 1:   # (_ai_run_planned_fleets)
        player._ai_fleet_planned = {**(getattr(player, '_ai_fleet_planned', None) or {}), line_name: planned_fleet}
    _ai_record_line_service_type(ops, line_name, 'commuter')
    try:
        opened = _ai_open_line_with_two_stations(
            ops, player, line_name, route, is_bus_line=False, service_type='commuter',
        )
    except Exception:
        opened = False
    if not opened:
        _ai_withdraw_new_builds(ops, player, snapshot)
        return None
    return result


AI_TRUNK_SECONDS = 230.0    # the search for the long line between major centres, on a clock of its own
AI_TRUNK_LEG_SECONDS = 75.0 # one stretch of it, from centre to centre
AI_TRUNK_TUNNEL_WORTH = 0.5 # a way that needs a tunnel under water counts for this share of its profit
AI_TRUNK_MAX_TRIES = 5      # pairs of centres it tries to join


def _ai_trunk_line_due(ops, player) -> bool:
    """True when a commuter rail company has the money for its long line between major centres
    (game_presets.AI_TRUNK_*), and neither has nor is building it."""
    from ai_specialties import COMMUTER_RAIL, specialties_of
    from game_presets import AI_TRUNK_MIN_MONEY
    if (getattr(player, 'is_ai', False) is not True or _AI_BUILD_CREDIT or COMMUTER_RAIL not in specialties_of(player)
            or not player.get_line_names()
            or int(ops.get_year()) < int(getattr(player, '_ai_trunk_next_year', 0) or 0)
            or _ai_trunk_money(ops, player) < float(ops.inflate_economic_value(AI_TRUNK_MIN_MONEY, max_factor=10.0))):
        return False
    name = getattr(player, '_ai_trunk_line', None)
    return not name or (name not in player.get_line_names() and not any(
        (b.get('data') or {}).get('name') == name for b in ops.get_build_queue() or [] if b.get('type') == 'line'))


def _ai_trunk_money(ops, player) -> int:
    """What the company may spend on it: its cash less the usual reserve and two years of last year's loss."""
    from game_presets import AI_CASH_EXPANSION_RESERVE
    loss = max(0.0, -float(getattr(player, 'last_year_net', 0) or 0))
    return max(0, int(float(ops.get_player_money(player)) - 2.0 * loss
                      - float(ops.inflate_economic_value(AI_CASH_EXPANSION_RESERVE, max_factor=10.0))))


def _ai_major_centers(game_map) -> list:
    """The map's major population centres, the largest first: (its busiest cell, people around it)."""
    import numpy as np
    from game_presets import (
        AI_TRUNK_CENTER_RADIUS_MILES, AI_TRUNK_CENTER_SHARE, AI_TRUNK_CENTER_SPACING_MILES, AI_TRUNK_CENTERS,
    )
    from street_growth import _people_around
    miles = game_map.miles_per_grid_unit()
    people = np.zeros((int(game_map.width) + 1, int(game_map.height) + 1))
    for (x, y), n in _ai_qualifying_population_cells(game_map, 1):
        if 0 <= x < people.shape[0] and 0 <= y < people.shape[1]:
            people[int(x), int(y)] = n
    around = _people_around(people, AI_TRUNK_CENTER_RADIUS_MILES / miles)
    for x, y in getattr(game_map, '_shore_spots', None) or {}:   # (no line ends where the middle is water)
        people[x, y] = 0.0
    gx, gy = np.ogrid[:people.shape[0], :people.shape[1]]
    centers, left = [], around.copy()
    while len(centers) < AI_TRUNK_CENTERS:
        i, j = np.unravel_index(int(left.argmax()), left.shape)
        size = float(left[i, j])
        if size <= 0 or (centers and size < AI_TRUNK_CENTER_SHARE * centers[0][1]):
            break
        off = np.hypot(gx - i, gy - j) * miles
        x, y = np.unravel_index(int(np.where(off <= AI_TRUNK_CENTER_RADIUS_MILES, people, -1.0).argmax()), people.shape)
        centers.append(((float(x), float(y)), int(size)))
        left[off < AI_TRUNK_CENTER_SPACING_MILES] = -1.0
    return centers


def _ai_trunk_paths(game_map, year: int) -> list:
    """Ways for a long line: (its major centres [end, on the way..., end], whether land or bridges join them)."""
    from game_presets import AI_TRUNK_CENTER_SPACING_MILES, AI_TRUNK_MAX_DETOUR, AI_TRUNK_MAX_MILES, AI_TRUNK_MIN_MILES
    from land_regions import regions_for_points
    centers, miles = _ai_major_centers(game_map), game_map.miles_per_grid_unit()
    if len(centers) < 2:
        return []
    regions = regions_for_points(game_map, year, [c[0] for c in centers])

    def joined(i, j) -> bool:   # (by land, or by a bridge)
        return regions is None or regions[i] == regions[j]

    def length(path) -> float:
        return sum(math.dist(centers[i][0], centers[j][0]) for i, j in zip(path, path[1:])) * miles

    paths = []
    for i in range(len(centers)):
        for j in range(i + 1, len(centers)):
            direct = length([i, j])
            if not AI_TRUNK_MIN_MILES <= direct <= AI_TRUNK_MAX_MILES:
                continue
            path = [i, j]
            for k in range(len(centers)):   # (the largest first, each where it fits best)
                if k in path or not (joined(i, k) or joined(j, k)):
                    continue
                longer = min((path[:at] + [k] + path[at:] for at in range(1, len(path))), key=length)
                if (length(longer) <= AI_TRUNK_MAX_DETOUR * direct
                        and all(length([a, b]) >= AI_TRUNK_CENTER_SPACING_MILES for a, b in zip(longer, longer[1:]))):
                    path = longer
            paths.append(([centers[k] for k in path], all(joined(a, b) for a, b in zip(path, path[1:]))))
    return paths


def _ai_try_trunk_line(ops, player, game_map, current_year: int, rng, *, existing_routes=None) -> Optional[dict]:
    """Queue the company's long commuter rail line joining major population centres: the way
    expected to earn the most that it can pay for. The centres on the way get a station at once."""
    from ai_commuter_router import find_ai_commuter_route, join_commuter_routes
    from game_presets import AI_TRUNK_MAX_MILES, AI_TRUNK_MIN_MILES, AI_TRUNK_PAYBACK_YEARS, AI_TRUNK_RETRY_YEARS
    player._ai_trunk_next_year = int(current_year) + AI_TRUNK_RETRY_YEARS
    miles = game_map.miles_per_grid_unit()
    turn_ends = getattr(ops, '_ai_turn_deadline_mono', None)
    started = ai_clock.now()
    own_end = started + AI_TRUNK_SECONDS * AI_CLOCK_REAL_SECONDS
    ops._ai_turn_deadline_mono = own_end
    legs: dict = {}

    def leg(a, b):
        if (a, b) not in legs:
            budget = max(3.0, min(AI_TRUNK_LEG_SECONDS, _ai_turn_time_remaining(ops) - 3.0))
            legs[(a, b)] = find_ai_commuter_route(
                game_map, *a, *b, current_year, time_budget_sec=budget * AI_CLOCK_REAL_SECONDS)
        return legs[(a, b)]

    def routed(path):
        """(the centres joined, the route): centres on the way that no route reaches are left out."""
        path = list(path)
        while not _ai_turn_time_low(ops, 5.0):
            failed = next((k for k in range(len(path) - 1) if not leg(path[k][0], path[k + 1][0])), None)
            if failed is None:
                parts = [leg(a[0], b[0]) for a, b in zip(path, path[1:])]
                route = parts[0] if len(parts) == 1 else join_commuter_routes(game_map, parts, current_year)
                if route:
                    return path, route
                failed = 0
            if len(path) <= 2:
                break
            del path[failed + 1 if failed + 1 < len(path) - 1 else failed]
        return None, None

    def people_at(center) -> int:
        return max(1, int(game_map.get_population(*center[0])))

    try:
        worth = []
        for path, by_land in _ai_trunk_paths(game_map, current_year):
            if worth and _ai_turn_time_low(ops, AI_TRUNK_SECONDS / 2):
                break
            points = [c[0] for c in path]
            profit = _estimate_line_profit(
                people_at(path[0]), people_at(path[-1]), _route_polyline_length(points), 0, current_year, ops=ops,
                route_points=points, player=player, is_bus=False)
            if profit > 0:
                worth.append((profit * (1.0 if by_land else AI_TRUNK_TUNNEL_WORTH), path))
        worth.sort(key=lambda item: -item[0])
        for _profit, path in worth[:AI_TRUNK_MAX_TRIES]:
            if _ai_turn_time_low(ops, 5.0):
                break
            path, route = routed(path)
            if not route:
                continue
            result = _ai_commuter_pair_line(
                ops, player, game_map, (path[0][0], people_at(path[0])), (path[-1][0], people_at(path[-1])),
                current_year, _ai_trunk_money(ops, player), rng, existing_routes=existing_routes,
                max_len=AI_TRUNK_MAX_MILES / miles, min_len=AI_TRUNK_MIN_MILES / miles, profit_check=True,
                game_start_year=_game_start_year(ops), route=route, payback_years=AI_TRUNK_PAYBACK_YEARS)
            if result:
                player._ai_trunk_line = result['line_name']
                _ai_add_trunk_stations(ops, player, game_map, result['line_name'], route, [c[0] for c in path[1:-1]])
                return result
    except Exception:
        logger.exception("AI long commuter line search failed")
    finally:
        ops._ai_turn_deadline_mono = turn_ends
        if isinstance(turn_ends, float):   # (its own time: the turn's clock goes on from where it was)
            ops._ai_turn_deadline_mono = turn_ends + min(ai_clock.now() - started, own_end - started)
    return None


def _ai_add_trunk_stations(ops, player, game_map, line_name: str, route: list, centers: list) -> None:
    """A station at each centre the new line passes through, as far as the money goes."""
    for center in centers:
        if ops.get_player_money(player) < _ai_station_cost_each(ops):
            return
        near = sorted(route[1:-1], key=lambda p: math.dist(p, center))[:8]
        spot = next((p for p in near if _ai_planned_endpoint_station_viable(
            ops, player, game_map, float(p[0]), float(p[1]), line_name, None, False)), None)
        if spot is None:
            continue
        x, y = float(spot[0]), float(spot[1])
        name = _ai_resolve_unique_station_name(
            ops, player, _generate_ai_station_name(ops, game_map, x, y, ops.get_year(), line_name=line_name),
            x=x, y=y, line_name=line_name)
        try:
            _ai_submit_build(ops, player, 'create_station', station_name=name, x=x, y=y, line_names=[line_name])
        except ValueError:
            continue


def _try_build_commuter_rail_line(ops, player, game_map, current_year: int, *args, **kwargs) -> Optional[dict]:
    """First the long line between major centres, when due (_ai_try_trunk_line), else
    _search_commuter_rail_line; a rich company (AI_RICH_COMMUTER_LINES) gets at least
    AI_COMMUTER_RICH_SECONDS on the turn clock for it once a turn, whatever is left of the turn's."""
    if _ai_trunk_line_due(ops, player):
        trunk = _ai_try_trunk_line(ops, player, game_map, current_year, args[1] if len(args) > 1 else kwargs['rng'],
                                   existing_routes=kwargs.get('existing_routes'))
        if trunk:
            return trunk
        if _ai_specialty_line_limit_reached(ops, player):
            return None
    turn_ends = getattr(ops, '_ai_turn_deadline_mono', None)
    longer = (isinstance(turn_ends, float) and not _AI_BUILD_CREDIT
              and getattr(player, '_ai_commuter_long_search', None) != int(current_year)
              and _ai_cash_expansion_lines(ops, player) >= AI_RICH_COMMUTER_LINES)
    if not longer:
        return _search_commuter_rail_line(ops, player, game_map, current_year, *args, **kwargs)
    player._ai_commuter_long_search = int(current_year)
    started = ai_clock.now()
    own_end = started + AI_COMMUTER_RICH_SECONDS * AI_CLOCK_REAL_SECONDS
    ops._ai_turn_deadline_mono = max(turn_ends, own_end)
    try:
        return _search_commuter_rail_line(ops, player, game_map, current_year, *args, **kwargs)
    finally:
        # (its own time: the turn's clock goes on from where it was)
        ops._ai_turn_deadline_mono = turn_ends + min(ai_clock.now() - started, own_end - started)


def _search_commuter_rail_line(
    ops, player, game_map, current_year: int, spendable: int, rng,
    *, existing_routes=None, max_len: float, min_len: float,
    profit_check: bool, game_start_year: int,
) -> Optional[dict]:
    """Queue a commuter rail line from a city to a town outside it (or to another city).

    One end comes from the specialty's top population fraction (2%) of the points that qualify
    (population at least the game's minimum), the other from the next AI_COMMUTER_OUTER_TOWN_FRACTION
    of them. AI_COMMUTER_FIRST_POINTS of them are drawn at random, half from each, and every
    pairing of a fitting length is tried, those with the most open country between them (long
    stretches at ground level) preferred; when none works,
    AI_COMMUTER_MORE_POINTS different points are drawn and only the new pairings are tried, and
    so on until a line is queued, the points run out or the turn's time does."""
    # The searches are slow: one round per year at most, and a pause after a round finds nothing
    # (a company's first line is always searched for).
    first_line = not (player.get_line_names() or [])
    if not first_line and int(getattr(player, 'ai_commuter_next_search_year', 0) or 0) > int(current_year):
        return None
    player.ai_commuter_next_search_year = int(current_year) + 1
    if first_line:
        # A first commuter line is short enough to open soon (it earns nothing until then).
        from ai_specialties import COMMUTER_RAIL, first_line_length_bounds
        first_min, first_max = first_line_length_bounds(COMMUTER_RAIL, game_map)
        if first_max is not None:
            if first_min is not None:
                min_len = min(float(min_len), float(first_min))
            max_len = max(float(min_len) + 0.5, min(float(max_len), float(first_max)))

    min_pop = _ai_min_population(ops)
    qualifying = _ai_qualifying_population_cells(game_map, min_pop)
    if len(qualifying) < 2:
        return None
    qualifying.sort(key=lambda item: -item[1])
    from ai_specialties import COMMUTER_RAIL, PROFILES
    top_fraction = float(PROFILES[COMMUTER_RAIL].get('top_population_fraction') or 0.02)
    top = qualifying[:max(2, int(math.ceil(len(qualifying) * top_fraction)))]
    from game_presets import (
        AI_COMMUTER_OPEN_COUNTRY_BONUS, AI_COMMUTER_OPEN_POPULATION, AI_COMMUTER_OUTER_TOWN_FRACTION,
    )
    cities = list(top)
    towns = qualifying[len(top):max(len(top), int(math.ceil(len(qualifying) * AI_COMMUTER_OUTER_TOWN_FRACTION)))]
    rng.shuffle(cities)
    rng.shuffle(towns)
    in_city = set()   # (the drawn points that are in a city)

    def draw(k: int) -> list:
        out = []
        while (cities or towns) and len(out) < k:
            pool = cities if cities and (len(out) % 2 == 0 or not towns) else towns
            cell, _pop = pool.pop()
            anchor = _ai_qualifying_anchor(rng, game_map, cell, min_pop)
            if anchor is not None:
                out.append(anchor)
                if pool is cities:
                    in_city.add(id(anchor))
        return out

    def fits(a, b) -> bool:
        d = math.hypot(a[0][0] - b[0][0], a[0][1] - b[0][1])
        return min_len <= d <= max_len and (id(a) in in_city or id(b) in in_city)

    pop_map = getattr(game_map, 'population', None) or {}

    def open_share(a, b) -> float:
        """Share of the way from a to b through open country."""
        (x1, y1), (x2, y2) = a[0], b[0]
        n = max(2, int(2 * math.hypot(x2 - x1, y2 - y1)))
        return sum(int(pop_map.get((round(x1 + (x2 - x1) * i / n), round(y1 + (y2 - y1) * i / n)), 0) or 0)
                   < AI_COMMUTER_OPEN_POPULATION for i in range(n + 1)) / (n + 1)

    # (a first line is chosen from more places: the company lives or dies by it; so is one built
    # with idle cash)
    picked = draw(AI_COMMUTER_FIRST_POINTS * (4 if first_line or _ai_cash_expansion_lines(ops, player) else 1))
    new_pairs = [(a, b) for i, a in enumerate(picked) for b in picked[i + 1:] if fits(a, b)]
    searches = 0
    missed = {}   # (failed searches by end)
    while True:
        # The pairs expected to earn the most first (as the crow flies: the routes are slow to
        # find), out of the ones with the most people at both ends for their length.
        new_pairs.sort(key=lambda pair: -math.sqrt(float(pair[0][1]) * float(pair[1][1])) * math.dist(pair[0][0], pair[1][0]) ** 0.5)
        del new_pairs[AI_COMMUTER_PAIRS_JUDGED:]
        worth = {}
        for k, pair in enumerate(new_pairs):
            if worth and _ai_turn_time_low(ops, 5.0):
                del new_pairs[k:]      # (no time left: the most promising ones have been judged)
                break
            worth[id(pair)] = _estimate_line_profit(
                int(pair[0][1]), int(pair[1][1]), math.dist(pair[0][0], pair[1][0]), 0, current_year,
                game_start_year=game_start_year, ops=ops, route_points=[pair[0][0], pair[1][0]],
                player=player, is_bus=False)
        for pair in new_pairs:
            if worth[id(pair)] > 0:
                worth[id(pair)] *= 1.0 + AI_COMMUTER_OPEN_COUNTRY_BONUS * open_share(*pair)
                # (a long route takes longer to find than the turn may have left)
                worth[id(pair)] *= min(1.0, AI_COMMUTER_EASY_LENGTH / math.dist(pair[0][0], pair[1][0]))
        new_pairs.sort(key=lambda pair: -worth[id(pair)])
        for pair in new_pairs:
            if profit_check and worth[id(pair)] <= 0:
                break
            a, b = pair
            if searches >= AI_COMMUTER_MAX_SEARCHES or _ai_turn_time_low(ops, 5.0):
                break
            if max(missed.get(id(a), 0), missed.get(id(b), 0)) >= AI_COMMUTER_END_TRIES:
                continue
            searches += 1
            result = _ai_commuter_pair_line(
                ops, player, game_map, a, b, current_year, spendable, rng,
                existing_routes=existing_routes, max_len=max_len, min_len=min_len,
                profit_check=profit_check, game_start_year=game_start_year,
            )
            if result:
                if _ai_cash_expansion_lines(ops, player):
                    player.ai_commuter_next_search_year = int(current_year)   # (money for more this turn)
                return result
            for end in pair:
                missed[id(end)] = missed.get(id(end), 0) + 1
        if searches >= AI_COMMUTER_MAX_SEARCHES or _ai_turn_time_low(ops, 5.0) or not (cities or towns):
            break
        more = draw(AI_COMMUTER_MORE_POINTS)
        if not more:
            break
        new_pairs = [(a, b) for a in more for b in picked if fits(a, b)]
        new_pairs += [(a, b) for i, a in enumerate(more) for b in more[i + 1:] if fits(a, b)]
        picked += more
    # (cut short by the clock: again next year)
    cut_short = _ai_turn_time_low(ops, 5.0) and searches < AI_COMMUTER_MAX_SEARCHES
    player._ai_commuter_missed_year = int(current_year)
    player.ai_commuter_next_search_year = int(current_year) + (1 if cut_short else AI_COMMUTER_RETRY_YEARS)
    if searches:
        _ai_note_street_compliance_issue(
            ops, player, f"No commuter rail route found for {searches} endpoint pair(s).",
        )
    return None


AI_MAX_SHARED_IF_IT_PAYS = 0.6    # most of a route along other lines when no other way exists
AI_MAX_OVERLAPPED_ROUTES = 12     # routes along other lines' streets that do not count as tries
MAX_COMMUTER_ROUTE_STRETCH = 1.5  # a commuter route may be this much longer than the longest pair


def _try_build_line(ops, player, *args, **kwargs) -> Optional[dict]:
    """Search for a new line (see _try_build_line_search), unless this turn's searches already
    found enough or the last AI_SEARCH_MAX_FAILED_LINE_SEARCHES found nothing. No search while
    a finished line runs no vehicle (_ai_idle_lines_block_new_lines)."""
    if _ai_idle_lines_block_new_lines(ops, player):
        return None
    if float(getattr(player, 'last_year_net', 0) or 0) <= 0:
        # A company not yet making money finishes one line before it starts another; in its first
        # years, with money in hand, AI_EARLY_LINES_AT_ONCE may be on the way.
        from game_presets import AI_EARLY_LINES_AT_ONCE
        early = _ai_early_years(ops, player) and _ai_cash_expansion_lines(ops, player) > 0
        rich = _ai_loss_is_small(ops, player)   # (it loses money because its cash lies idle)
        at_once = max(AI_EARLY_LINES_AT_ONCE if early or rich else 1, _ai_idle_cash_lines(ops, player))
        if _ai_lines_on_the_way(ops, player) >= at_once:
            return None
        if _ai_early_years(ops, player) and not early and player.get_line_names() and not _AI_BUILD_CREDIT:
            return None   # (what is left must carry the lines it has until they earn)
    tally = _ai_turn_search(ops)
    if tally is not None and not _ai_search_needs_line(ops, player):
        from game_presets import AI_SEARCH_MAX_FAILED_LINE_SEARCHES
        allowed = AI_SEARCH_MAX_FAILED_LINE_SEARCHES + (2 if ai_plays_to_win(player) else 0)
        allowed += min(2, _ai_cash_expansion_lines(ops, player))   # (idle cash: keep looking)
        if _ai_search_enough(ops, player) or tally['failed_lines'] >= allowed:
            return None
    result = _try_build_line_search(ops, player, *args, **kwargs)
    found = _ai_line_create_result_ok(result)
    if found:
        player._ai_last_line_year = int(ops.get_year())
    if player.get_line_names() and (found or not _ai_turn_time_low(ops, 8.0)):
        # (a search cut short by the clock says nothing about the places left)
        _ai_note_kind_search(player, _AI_TURN_SPECIALTY, ops.get_year(), found)
    if tally is not None:
        if _ai_line_create_result_ok(result):
            tally['found'] += 1
            tally['failed_lines'] = 0
        else:
            tally['failed_lines'] += 1
    return result


def _try_build_line_search(ops, player, game_map, spendable: int, current_year: int, points_with_pop: list = None, rng: random.Random = None, existing_routes: list = None, preset=None) -> Optional[dict]:
    """Attempt to build a profitable line. Uses street polylines if preset provides; else population points.
    Respects ai_min_population from game settings for minimum endpoint population.
    Avoids overlapping with existing lines. All lines must be at least 500m and must not overlap with themselves.
    points_with_pop: optional pre-fetched list from run_ai_turn (avoids redundant sort on large maps).
    existing_routes: optional pre-fetched list from run_ai_turn (avoids redundant work per turn).
    rng: optional per-player RNG for differentiation (different AIs pick different routes).
    preset: optional pre-loaded map preset (avoids repeated load_map_preset in get_preset_road_segment_points)."""
    if not ai_capital_spending_allowed_vs_idle(ops, player, spendable):
        return None
    rng = rng or random.Random()
    gsy = _game_start_year(ops)
    first_game_year = _is_first_game_year(ops, current_year)
    early_growth_build = _years_from_game_start(ops, current_year) < AI_EARLY_GROWTH_YEARS
    post_bootstrap_build = _years_from_game_start(ops, current_year) > AI_BOOTSTRAP_TURNS
    if post_bootstrap_build:
        payback_years = AI_SUSTAINED_PROFIT_PAYBACK_YEARS
    elif early_growth_build:
        payback_years = AI_EARLY_PAYBACK_YEARS
    else:
        payback_years = 10
    if existing_routes is None:
        existing_routes = _get_existing_line_routes_for_overlap(ops, game_map)
    game = ops.get_game() if ops else None
    min_pop_for_build = _ai_min_population(ops)
    is_first = _is_first_line_for_player(ops, player, game_map)
    min_line_length = max(
        MIN_FIRST_LINE_LENGTH_GRID if is_first else MIN_LINE_LENGTH_GRID,
        AI_LOCAL_STOP_SPACING_GRID,
    )
    preset_name = getattr(game_map, 'map_preset_name', None)
    if preset_name:
        from map_preset_loader import load_map_preset, preset_has_water_areas
        if preset is None:
            preset = load_map_preset(preset_name)
        if preset and hasattr(preset, 'get_road_segment_points_for_ai'):
            mandatory_opener = (first_game_year and is_first) or (
                _years_from_game_start(ops, current_year) <= 0 and is_first
            )
            if _ai_osm_build_budget_exhausted(ops, first_opener=mandatory_opener) and not mandatory_opener:
                return None
            _ai_record_osm_build_call(ops)
            opener_relaxed = mandatory_opener or first_game_year
            result = _try_build_osm_line_from_population_pairs(
                ops, player, game_map, spendable, current_year,
                points_with_pop=points_with_pop, rng=rng,
                existing_routes=existing_routes, preset=preset,
                relaxed=opener_relaxed,
            )
            if _ai_line_create_result_ok(result):
                if mandatory_opener:
                    _ai_mark_first_year_opener_attempted(ops)
                return result
            return None
    if preset_name:
        from map_preset_loader import load_map_preset
        _p = load_map_preset(preset_name)
        if _p and hasattr(_p, 'get_road_segment_points_for_ai'):
            # Hard rule: OSM/road-polylines presets must NEVER fall back to straight population-point builds.
            # If no road corridor is available this attempt, return None and let callers retry with other seeds/years.
            return None
    # existing_routes already set at function entry if None
    # Map-agnostic 36 sections: prefer building first line in a section not yet used (any map)
    used_sections = get_used_sections_for_first_line(ops, game_map, existing_routes=existing_routes)
    # Candidate endpoints for point-to-point fallback (OSM maps use street polylines instead).
    pop_map = getattr(game_map, 'population', None) or {}
    w, h = _map_width_height(game_map)
    if points_with_pop is None and pop_map:
        use_osm_roads = bool(
            preset and hasattr(preset, 'get_road_segment_points_for_ai')
        )
        if use_osm_roads or not is_first:
            points_with_pop = _get_population_points_sorted_by_population(
                game_map, max_points=_MAX_BUILD_CANDIDATES,
            )
        else:
            deleted = getattr(game_map, '_deleted_population_points', set()) or set()
            by_quad = [[] for _ in range(4)]
            for (x, y), pop in (pop_map or {}).items():
                if pop <= 0 or (x, y) in deleted:
                    continue
                q = (0 if x < w / 2 else 1) + (0 if y < h / 2 else 2)
                by_quad[q].append(((x, y), pop))
            for i in range(4):
                by_quad[i].sort(key=lambda p: p[1], reverse=True)
            pid = getattr(player, 'player_id', 0)
            my_q = pid % 4
            points_with_pop = []
            points_with_pop.extend(by_quad[my_q][:24])
            for q in range(4):
                if q != my_q:
                    points_with_pop.extend(by_quad[q][:8])
            if len(points_with_pop) < 2:
                points_with_pop = _get_population_points_sorted_by_population(game_map, max_points=24)
    if points_with_pop is None:
        points_with_pop = _get_population_points_sorted_by_population(game_map, max_points=_MAX_BUILD_CANDIDATES)
    elif not existing_routes:
        points_with_pop = points_with_pop[:min(_MAX_BUILD_CANDIDATES, len(points_with_pop))]
    if len(points_with_pop) < 2:
        # Only water segments may use point-to-point; on presets with water, do not build land straight lines here
        if preset_name:
            try:
                from map_preset_loader import preset_has_water_areas
                if preset_has_water_areas(preset_name):
                    return None
            except Exception:
                pass
        w, h = _map_width_height(game_map)
        min_dist = min_line_length
        fallbacks = [(5, h//2, 8, h//2), (5, h//2, 15, h//2), (w//4, 5, w//4, 12), (5, 5, 10, 5), (0, 0, 5, 0)]
        rng.shuffle(fallbacks)
        for x1, y1, x2, y2 in fallbacks:
            if 0 <= x1 <= w and 0 <= y1 <= h and 0 <= x2 <= w and 0 <= y2 <= h and (x1, y1) != (x2, y2):
                result = _try_create_line_from_endpoint_pair(
                    ops, player, game_map, (x1, y1), (x2, y2), spendable, current_year,
                    preset_name, preset, rng, min_dist, existing_routes=existing_routes,
                )
                if result:
                            return result
        return None

    # When other AIs built this turn, use more candidates (we already built points_with_pop from quadrants)
    max_cand = (48 if existing_routes else _MAX_BUILD_CANDIDATES)
    if is_first:
        pair_candidate_count = _ai_route_candidate_count(ops)
        candidates = _ai_random_population_build_candidates(
            game_map, rng, pair_candidate_count, min_pop=min_pop_for_build,
        )
    else:
        # A random selection from all the points that qualify (population at least the minimum).
        qualifying = _ai_qualifying_population_cells(game_map, min_pop_for_build)
        candidates = rng.sample(qualifying, min(max_cand, len(qualifying)))

    # Build (i,j) pairs, score by estimated profit (most profitable first)
    min_dist = min_line_length
    spec_min, max_dist = _ai_turn_length_bounds(game_map, current_year)
    if max_dist is not None:
        max_dist = max(float(max_dist), min_dist + 0.5)
    if spec_min is not None:  # first lines too: every line fits the company's specialty
        min_dist = max(min_dist, float(spec_min))
    pairs = []
    for i, ((p1, pop1)) in enumerate(candidates):
        for j, ((p2, pop2)) in enumerate(candidates):
            if i >= j:
                continue
            # Routes must end in populated areas
            if pop1 <= 0 or pop2 <= 0:
                continue
            dist = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
            if dist < min_dist or (max_dist is not None and dist > max_dist):
                continue
            from operations import _ai_land_straight_limit_applies, _ai_land_straight_segment_exceeds_limit
            if _ai_land_straight_limit_applies(game_map) and _ai_land_straight_segment_exceeds_limit(
                game_map, float(p1[0]), float(p1[1]), float(p2[0]), float(p2[1]), planning_only=True,
            ):
                continue
            # For presets with water areas: reject straight lines across land (must use streets); allow ferries (across water)
            if preset_name and preset_has_water_areas(preset_name):
                if _straight_line_crosses_land(p1, p2, game_map, preset_name):
                    continue
            est_cost = max(15, int(150 * dist))
            if est_cost > spendable:
                continue
            est_profit = _estimate_line_profit(
                pop1, pop2, dist, est_cost, current_year, game_start_year=gsy,
                ops=ops, route_points=[p1, p2], existing_routes=existing_routes,
            )
            if est_profit <= 0 and not first_game_year:
                if est_profit < -max(1200, est_cost // 4):
                    continue
            if not first_game_year and est_profit < 0 and est_profit * payback_years < est_cost * 2:
                continue
            if early_growth_build:
                # During bootstrap years, keep noise small so high-pop/profitable corridors win consistently.
                noise = rng.uniform(-0.2, 0.2) * max(1, abs(est_profit))
            else:
                noise = rng.uniform(-0.8, 0.8) * max(1, abs(est_profit))
            pairs.append((est_profit + noise, p1, p2))
    # Prefer this AI's assigned section first, then unused sections, so all AIs build in different areas and are profitable by turn 10
    my_section = get_preferred_section_for_player(player, game_map, ops)

    def _pair_section_used(s_p1_p2):
        _, p1, p2 = s_p1_p2
        mx = (p1[0] + p2[0]) / 2
        my = (p1[1] + p2[1]) / 2
        return point_to_section(game_map, mx, my) in used_sections

    def _pair_in_my_section(s_p1_p2):
        _, p1, p2 = s_p1_p2
        mx = (p1[0] + p2[0]) / 2
        my = (p1[1] + p2[1]) / 2
        return point_to_section(game_map, mx, my) == my_section

    # Sort: in bootstrap years prioritize profitability; section spread is only a tiebreaker.
    def _section_sort_key(x):
        in_my = _pair_in_my_section(x)
        used = _pair_section_used(x)
        return (-x[0], 0 if in_my else 1, 1 if used else 0)

    # Sort: profitability first; section spread only when other lines already exist.
    def _score_sort_key(x):
        return -x[0]

    if is_first:
        pairs.sort(key=_score_sort_key)
        top_band = min(8, len(pairs))
        if top_band > 1:
            band = pairs[:top_band]
            rng.shuffle(band)
            pairs = band + pairs[top_band:]
    elif existing_routes and pairs:
        non_ov = [
            (s, p1, p2) for s, p1, p2 in pairs
            if not _segment_overlaps_existing_routes(p1, p2, existing_routes, game_map=game_map)
        ]
        ov = [
            (s, p1, p2) for s, p1, p2 in pairs
            if _segment_overlaps_existing_routes(p1, p2, existing_routes, game_map=game_map)
        ]
        # Prefer pairs whose midpoint is outside existing route bbox (so operations won't reject for overlap)
        def _midpoint_outside_bbox(s_p1_p2, bbox_margin=15):
            _, p1, p2 = s_p1_p2
            mx = (p1[0] + p2[0]) / 2
            my = (p1[1] + p2[1]) / 2
            return not (bbox[0] - bbox_margin <= mx <= bbox[2] + bbox_margin and bbox[1] - bbox_margin <= my <= bbox[3] + bbox_margin)
        if existing_routes and non_ov:
            all_pts = [pt for route in existing_routes for pt in route]
            if all_pts:
                bbox = (min(p[0] for p in all_pts), min(p[1] for p in all_pts), max(p[0] for p in all_pts), max(p[1] for p in all_pts))
                far = [(s, p1, p2) for s, p1, p2 in non_ov if _midpoint_outside_bbox((s, p1, p2))]
                near = [(s, p1, p2) for s, p1, p2 in non_ov if not _midpoint_outside_bbox((s, p1, p2))]
                non_ov = far + near if far else non_ov
        # Only allow non-overlapping pairs when other lines exist; never build an overlapping first segment
        pairs = sorted(non_ov, key=_section_sort_key)
        # Do not add ov to pairs - AI must not start a line overlapping another line
        # First turn: if no non-overlapping pairs, try again with more candidates so all AIs can build
        if not pairs and first_game_year and is_first and len(points_with_pop) >= 2:
            qualifying = _ai_qualifying_population_cells(game_map, min_pop_for_build)
            candidates_first = rng.sample(qualifying, min(80, len(qualifying)))
            pairs = []
            for i, ((p1, pop1)) in enumerate(candidates_first):
                for j, ((p2, pop2)) in enumerate(candidates_first):
                    if i >= j or pop1 <= 0 or pop2 <= 0:
                        continue
                    dist = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
                    if dist < min_dist:
                        continue
                    if preset_name and preset_has_water_areas(preset_name):
                        if _straight_line_crosses_land(p1, p2, game_map, preset_name):
                            continue
                    est_cost = max(15, int(150 * dist))
                    if est_cost > spendable:
                        continue
                    if not _segment_overlaps_existing_routes(p1, p2, existing_routes, game_map=game_map):
                        est_profit = _estimate_line_profit(
                pop1, pop2, dist, est_cost, current_year, game_start_year=gsy,
                ops=ops, route_points=[p1, p2], existing_routes=existing_routes,
            )
                        noise = rng.uniform(-0.2, 0.2) * max(1, abs(est_profit))
                        pairs.append((est_profit + noise, p1, p2))
            pairs.sort(key=_section_sort_key)
    else:
        pairs.sort(key=_section_sort_key)

    redirected, shared = ([], [])
    if not is_first:
        redirected, shared = _ai_shared_station_pairs(
            ops, player, game_map, min_line_length, max(min_line_length + 1.0, 8.0), rng,
        )
    # When we have non-overlapping pairs (other AIs built this turn), try them in order first
    if existing_routes and pairs and not _segment_overlaps_existing_routes(
        pairs[0][1], pairs[0][2], existing_routes, game_map=game_map
    ):
        pass  # pairs already sorted with non_ov first
    else:
        # Pick from a scored top band; first lines use wider randomization across games.
        if is_first:
            top_n = min(6, len(pairs))
        elif early_growth_build and is_first:
            top_n = min(6, len(pairs))
        else:
            top_n = min(6 if early_growth_build else 12, len(pairs))
        if top_n == 0 and not (redirected or shared):
            return None
        if top_n:
            idx = rng.randint(0, top_n - 1) if top_n > 1 else 0
            pairs = [pairs[idx]] + [p for i, p in enumerate(pairs) if i != idx]

    max_attempts = 15 if existing_routes else _MAX_LINE_CREATE_ATTEMPTS
    if first_game_year and is_first:
        max_attempts = min(max_attempts, 4)
    elif not is_first:
        pairs = _ai_order_pairs_with_shared_stations(
            pairs, redirected, shared, lambda a, b: (0.0, a, b), rng,
        )
        max_attempts += len(redirected)
    attempts = 0
    pairs = _ai_prefer_connected_pairs(pairs, game_map, ops)
    for score, p1, p2 in pairs:
        if attempts >= max_attempts or _ai_turn_time_exceeded(ops):
            break
        attempts += 1
        line_name = _generate_ai_line_name(
            player, rng, ops=ops, route_points=[p1, p2], current_year=current_year,
        )
        # Only build a ferry when the segment actually crosses open water (60m rule), not on every water map.
        is_ferry = _ai_segment_qualifies_as_ferry(p1, p2, game_map, preset_name or "")
        if is_ferry and not _ai_turn_allows_ferry_lines(ops, player):
            continue
        if not is_ferry and _ai_turn_build_mode(ops, current_year) == 'ferry':
            continue  # ferry companies build ferries only
        use_bus = (not is_ferry) and _ai_turn_build_mode(ops, current_year) == 'bus'
        if is_ferry:
            points = [p1, p2]
            dist = _ai_chord_length_grid(p1, p2)
        else:
            points = _ai_route_between_points(
                p1, p2, game_map, preset_name or '', current_year,
            )
            if not points or len(points) < 2:
                continue
            dist = _route_polyline_length(points)
        if preset_name and preset_has_water_areas(preset_name) and not is_ferry:
            continue  # never build land as point-to-point when map has water (must use OSM)
        if _ai_population_near_point(game_map, p1[0], p1[1]) <= 0 or _ai_population_near_point(game_map, p2[0], p2[1]) <= 0:
            continue
        if is_ferry:
            cost = max(15, int(FERRY_LENGTH_COST_PER_UNIT * dist * _ai_line_cost_factor(True)))  # ferry cost formula
            elev = ['water'] * (len(points) - 1)
        else:
            elev = _get_safe_elevation_levels(points, game_map, preset_name or '', base='street', year=int(ops.get_year()))
            # The game's own price, less the company's difficulty discount (a flat per-mile guess
            # here was many times too low).
            try:
                quote = int(ops.calculate_line_cost(points, elev, is_bus_line=use_bus)['cost'])
            except Exception:
                continue
            cost = max(15, int(ops.get_effective_cost_for_player(player, quote)))
            if cost > spendable:
                continue
        cost_info = {'cost': cost, 'length': dist, 'points_count': len(points), 'elevation_levels': elev}
        if not _ai_can_afford_line_with_two_stations(ops, player, cost):
            continue
        if not _ai_planned_route_endpoints_have_station_sites(
            ops, player, game_map, points, is_bus_hint=use_bus,
        ):
            continue
        snapshot = _ai_build_snapshot(ops, player)
        try:
            result = _ai_submit_build(ops, player, 'create_line', name=line_name, points=points,
                elevation_levels=elev,
                is_ferry_line=is_ferry,
                is_bus_line=use_bus,
            )
            if result.get('success', True):
                if is_ferry:
                    svc = "commuter"
                elif use_bus:
                    svc = _decide_ai_bus_service_type(points)
                else:
                    svc = _decide_ai_rail_service_type(points)
                _ai_record_line_service_type(ops, line_name, svc)
                if not _ai_open_line_with_two_stations(
                    ops, player, line_name, points, is_bus_line=use_bus, service_type=svc, is_ferry_line=bool(is_ferry),
                ):
                    _ai_withdraw_new_builds(ops, player, snapshot)  # no room for its two stations
                    continue
                if use_bus:
                    _try_assign_unassigned_bus_to_line(ops, player, line_name)
                return result
        except Exception:
            pass
    return None


def _get_all_station_coords(game_map, ops=None) -> list:
    """Return list of (x, y) for all stations on the map and queued station builds."""
    coords = []
    if hasattr(game_map, 'stations') and game_map.stations:
        for st in game_map.stations:
            if hasattr(st, 'get_position'):
                x, y = st.get_position()
            else:
                x = float(getattr(st, 'x', 0))
                y = float(getattr(st, 'y', 0))
            coords.append((x, y))
    if ops is not None and hasattr(ops, 'get_build_queue'):
        for build in ops.get_build_queue() or []:
            if build.get('type') != 'station':
                continue
            data = build.get('data') or {}
            try:
                coords.append((float(data.get('x')), float(data.get('y'))))
            except (TypeError, ValueError):
                continue
    return coords


def _ai_station_site_ok(ops, player, x: float, y: float) -> bool:
    """True if an AI may queue a stop at (x, y) per operations spacing rules."""
    if not _player_is_ai(player):
        return True
    if not hasattr(ops, 'assert_ai_stop_minimum_direct_separation'):
        return True
    try:
        ops.assert_ai_stop_minimum_direct_separation(player, x, y)
        return True
    except ValueError:
        return False


def _try_ai_add_station(ops, player, line_name: str, name: str, x: float, y: float) -> Optional[dict]:
    """Queue a station for an AI; returns result dict on success, None otherwise."""
    game_map = _ops_resolve_game_map(ops)
    if game_map and getattr((game_map.get_lines_by_name() or {}).get(line_name), 'duplicate_of', None):
        return None   # (an express keeps to its few stops)
    if game_map and not _ai_station_point_not_in_water(game_map, x, y):
        return None
    if not _ai_station_site_ok(ops, player, x, y):
        return None
    base = (name or "Station").strip()
    try_name = _ai_resolve_unique_station_name(
        ops, player, base, x=float(x), y=float(y), line_name=line_name,
    )
    try:
        r = ops.add_station_to_line_at_point(player, line_name, try_name, x, y)
        if r.get('success'):
            return {**r, 'station_name': try_name, 'line_name': line_name, 'point': (x, y)}
    except (ValueError, TypeError):
        pass
    for attempt in range(1, 12):
        alt = f"{base} ({attempt + 1})"
        try_name = _ai_resolve_unique_station_name(
            ops, player, alt, x=float(x), y=float(y), line_name=line_name,
        )
        try:
            r = ops.add_station_to_line_at_point(player, line_name, try_name, x, y)
            if r.get('success'):
                return {**r, 'station_name': try_name, 'line_name': line_name, 'point': (x, y)}
        except (ValueError, TypeError):
            continue
    return None


def _pick_station_point(ops, game_map, line_name: str, line, points_with_pop: list = None, exclude_pts: set = None, min_spacing: float = None, player=None) -> Optional[tuple]:
    """Pick a grid point ON the line for a new station. Always returns a point on the route.
    Scores route points by nearby population; stations must respect service-aware spacing.
    Uses full route including any pending extension segments (so AIs can add stations on extended segments)."""
    exclude_pts = exclude_pts or set()
    route = ops.get_line_route_including_extensions(line_name) if hasattr(ops, 'get_line_route_including_extensions') else (line.get_route() if hasattr(line, 'get_route') else [])
    if not route:
        return None
    if points_with_pop is None:
        points_with_pop = _get_population_points(game_map, max_points=_MAX_STATION_POINTS)
    if min_spacing is None:
        min_spacing = _get_ai_station_spacing(line_name=line_name, line=line)

    def _pt(p):
        if isinstance(p, (list, tuple)) and len(p) >= 2:
            return (float(p[0]), float(p[1]))
        return (float(getattr(p, 'x', 0)), float(getattr(p, 'y', 0)))

    # Exclude route points within spacing threshold of ANY station on the map or build queue.
    all_station_coords = _get_all_station_coords(game_map, ops)
    for sx, sy in all_station_coords:
        for i in range(len(route)):
            rx, ry = _pt(route[i])
            if math.hypot(rx - sx, ry - sy) < min_spacing:
                exclude_pts = exclude_pts | {(round(rx), round(ry))}

    best_pt = None
    best_score = -1
    # Sample route points (every Nth if long) to pick best by nearby population
    step = max(1, len(route) // 20)
    for i in range(0, len(route), step):
        rx, ry = _pt(route[i])
        key = (round(rx), round(ry))
        if key in exclude_pts:
            continue
        score = 0
        for (px, py), pop in (points_with_pop or []):
            if math.hypot(px - rx, py - ry) < 3:
                score += pop
        if score > best_score:
            best_score = score
            best_pt = (rx, ry)
    if best_pt is not None and _ai_population_near_point(game_map, best_pt[0], best_pt[1]) > 0:
        if _ai_station_point_not_in_water(game_map, best_pt[0], best_pt[1]):
            if player is None or _ai_station_site_ok(ops, player, best_pt[0], best_pt[1]):
                return best_pt
    # Fallback: any route point not excluded that still has nearby population
    for pt in route:
        rx, ry = _pt(pt)
        key = (round(rx), round(ry))
        if key not in exclude_pts and _ai_population_near_point(game_map, rx, ry) > 0:
            if not _ai_station_point_not_in_water(game_map, rx, ry):
                continue
            if player is None or _ai_station_site_ok(ops, player, rx, ry):
                return (rx, ry)
    # Last resort: interpolate along route for a point far enough from existing stations.
    line_stations = line.get_stations() if hasattr(line, 'get_stations') else []
    if line_stations:
        sx, sy = _pt((getattr(line_stations[-1], 'x', 0), getattr(line_stations[-1], 'y', 0)))
        for i in range(len(route) - 1):
            a, b = _pt(route[i]), _pt(route[i + 1])
            ax, ay = a[0], a[1]
            bx, by = b[0], b[1]
            seg_len = math.hypot(bx - ax, by - ay)
            if seg_len < 1e-9:
                continue
            for t in [0.25, 0.5, 0.75]:
                px = ax + t * (bx - ax)
                py = ay + t * (by - ay)
                if math.hypot(px - sx, py - sy) >= min_spacing:
                    # Also ensure not too close to any other station
                    if all(math.hypot(px - ox, py - oy) >= min_spacing for ox, oy in all_station_coords):
                        if _ai_population_near_point(game_map, px, py) > 0:
                            if not _ai_station_point_not_in_water(game_map, px, py):
                                continue
                            if player is None or _ai_station_site_ok(ops, player, px, py):
                                return (px, py)
    return None


def _pick_best_line_for_trainset(ops, player, trainset, line_names: list) -> Optional[str]:
    """Pick best line to assign trainset to (one with fewest trainsets)."""
    if not line_names:
        return None
    best = None
    best_count = 999
    for ln in line_names:
        count = len(ops.get_trainsets_by_line(player, ln))
        if count < best_count:
            best_count = count
            best = ln
    return best


# An extension may not head back toward where the line came from by more than this
# (grid units, ~1 km). Such a target is served by a new line from the end station instead.
AI_EXTENSION_MAX_BACKTRACK_GRID = 1.0
# Share of new-line searches that try lines starting at an existing own station first.
AI_SHARED_STATION_LINE_PREFERENCE = 0.7
# Once every line has been extended this many times, new lines come before more extensions.
AI_EXTENSIONS_PER_LINE_BEFORE_NEW_LINE = 2

import threading as _threading
_AI_EXTENSION_CONTEXT = _threading.local()      # .player: the AI currently planning extensions
_AI_REDIRECTED_TARGETS: dict = {}               # id(player) -> [(attach_pt, target_pt), ...]


def _ai_line_end_direction(route_pts: list, from_end: bool, span: float = 1.0):
    """Unit vector the line travels in as it reaches the end (measured over ~``span``)."""
    pts = list(route_pts) if from_end else list(reversed(route_pts))
    if len(pts) < 2:
        return None
    tip = pts[-1]
    back = pts[-2]
    for p in reversed(pts[:-1]):
        back = p
        if math.hypot(tip[0] - p[0], tip[1] - p[1]) >= span:
            break
    dx, dy = tip[0] - back[0], tip[1] - back[1]
    mag = math.hypot(dx, dy)
    return (dx / mag, dy / mag) if mag > 1e-9 else None


def _ai_extension_backtrack_grid(route: list, additional_points: list, extend_from_end: bool) -> float:
    """How far (grid units) an extension reaches back past its attach end, measured along
    the direction the line was travelling there; 0 when it only moves forward/sideways."""
    def _p(q):
        return (float(q[0]), float(q[1])) if isinstance(q, (list, tuple)) else (float(q.x), float(q.y))
    pts = [_p(q) for q in (route or [])]
    if len(pts) < 2 or not additional_points:
        return 0.0
    direction = _ai_line_end_direction(pts, extend_from_end)
    if direction is None:
        return 0.0
    tip = pts[-1] if extend_from_end else pts[0]
    worst = 0.0
    for q in additional_points:
        x, y = _p(q)
        along = (x - tip[0]) * direction[0] + (y - tip[1]) * direction[1]
        worst = max(worst, -along)
    return worst


def _extension_turn_ok(route: list, additional_points: list, extend_from_end: bool, max_degrees: float = 145.0) -> bool:
    """Extensions may turn freely, but may not run back more than
    AI_EXTENSION_MAX_BACKTRACK_GRID toward where the line came from. A rejected target
    is remembered so the AI serves it with a new line from that end instead."""
    if _ai_extension_backtrack_grid(route, additional_points, extend_from_end) <= AI_EXTENSION_MAX_BACKTRACK_GRID:
        return True
    player = getattr(_AI_EXTENSION_CONTEXT, 'player', None)
    if player is not None and route and additional_points:
        tip = route[-1] if extend_from_end else route[0]
        target = additional_points[-1]
        queue = _AI_REDIRECTED_TARGETS.setdefault(id(player), [])
        item = ((float(tip[0]), float(tip[1])), (float(target[0]), float(target[1])))
        if item not in queue:
            queue.append(item)
            del queue[:-6]
    return False


def _ai_own_station_points(ops, player) -> list:
    """(x, y) of the player's built stations."""
    own = set(player.get_line_names() or [])
    out = []
    for st in getattr(ops.get_map(), 'stations', None) or []:
        served = st.get_line_names() if hasattr(st, 'get_line_names') else getattr(st, 'line_names', [])
        if own.intersection(served or []):
            out.append((float(st.get_x()), float(st.get_y())))
    return out


def _ai_shared_station_pairs(ops, player, game_map, min_len: float, max_len: float, rng) -> tuple:
    """New-line endpoint pairs that start at one of the player's own stations.

    Returns (redirected, shared): ``redirected`` are targets an extension was not allowed
    to reach (the line would have run back on itself); ``shared`` pair a few existing
    stations with populous places in reach. Each item is (station_pt, target_pt)."""
    stations = _ai_own_station_points(ops, player)
    if not stations:
        _AI_REDIRECTED_TARGETS.pop(id(player), None)
        return [], []

    def _nearest_station(pt):
        best = min(stations, key=lambda s: math.hypot(s[0] - pt[0], s[1] - pt[1]))
        return best if math.hypot(best[0] - pt[0], best[1] - pt[1]) <= 0.5 else None

    redirected = []
    for attach, target in _AI_REDIRECTED_TARGETS.pop(id(player), []):
        st = _nearest_station(attach)
        if st is not None and math.hypot(target[0] - st[0], target[1] - st[1]) >= min_len:
            redirected.append((st, target))

    shared = []
    pop_points = _get_population_points_sorted_by_population(game_map, max_points=_MAX_BUILD_CANDIDATES)
    for st in rng.sample(stations, min(4, len(stations))):
        reach = []
        for pt, pop in pop_points:
            d = math.hypot(pt[0] - st[0], pt[1] - st[1])
            if min_len <= d <= max_len and _nearest_station(pt) is None:
                reach.append((pop * rng.uniform(0.8, 1.2), (float(pt[0]), float(pt[1]))))
        reach.sort(reverse=True)
        shared.extend((st, pt) for _score, pt in reach[:2])
    return redirected, shared


def _ai_order_pairs_with_shared_stations(pairs: list, redirected: list, shared: list, make_pair, rng) -> list:
    """Put redirected targets first, then (usually) shared-station pairs before the fully new
    ones, so AIs favour connected networks but still open separate lines too."""
    extra_redirect = [make_pair(a, b) for a, b in redirected]
    extra_shared = [make_pair(a, b) for a, b in shared]
    rng.shuffle(extra_shared)
    if rng.random() < AI_SHARED_STATION_LINE_PREFERENCE:
        return extra_redirect + extra_shared + list(pairs)
    return extra_redirect + list(pairs[:2]) + extra_shared + list(pairs[2:])


def _ai_extension_added_revenue(ops, line_name: str, route_pts: list, merged_pts: list, current_year: int) -> Optional[float]:
    """Yearly fare revenue an extension adds, from the trip matrix: the line's estimated riders
    with the extension minus without it (the line itself left out of the competition), at the
    fare riders accept that year on a line that long and fast. None when it cannot be estimated."""
    try:
        import ridership_matrix
        from game_presets import STEADY_PACE
        from ai_specialties import stop_spacing_grid
        spacing = stop_spacing_grid(_AI_TURN_SPECIALTY, ops.get_map())
        line = (ops.get_map().get_lines_by_name() or {}).get(line_name)
        speed, scale = _ai_line_speed(ops, line) if line is not None else None, ops.get_map().miles_per_grid_unit()
        pace = line.running_pace() if line is not None else STEADY_PACE
        fare, fare_now = (ops.planned_line_fare(int(current_year), _route_polyline_length(pts) * scale, speed, pace=pace,
                                                stops=len(ridership_matrix.planned_stops(pts, spacing, scale)) - 1)
                          for pts in (merged_pts, route_pts))
        kw = dict(stop_spacing=spacing, exclude_lines={line_name}, speed_mph=speed, pace=pace,
                  vehicles=max(1, len(line.vehicles or [])) if line is not None else 1)
        with_ext = ridership_matrix.estimate_planned_route_riders(ops, merged_pts, int(current_year), fare=fare, **kw)
        without = ridership_matrix.estimate_planned_route_riders(ops, route_pts, int(current_year), fare=fare_now, **kw)
        return float(with_ext) * fare - float(without) * fare_now
    except Exception:
        return None


def _try_osm_extend_via_population_targets(
    ops,
    player,
    game_map,
    line_name: str,
    line,
    route: list,
    spendable: int,
    current_year: int,
    points_with_pop: list,
    rng: random.Random,
    preset_name: str,
    *,
    require_profit_when_troubled: bool = False,
) -> Optional[dict]:
    """OSM extension: random population targets (hundredths), filtered by line direction, street-routed."""
    del points_with_pop  # extensions use fresh random candidates like new-line OSM builds
    if spendable < 100:
        return None

    def _pt(p):
        if isinstance(p, (list, tuple)) and len(p) >= 2:
            return (float(p[0]), float(p[1]))
        return (float(getattr(p, 'x', 0)), float(getattr(p, 'y', 0)))

    route_pts = [_pt(p) for p in route]
    if len(route_pts) < 2:
        return None
    start, end = route_pts[0], route_pts[-1]
    route_pt_set = {(round(p[0], 2), round(p[1], 2)) for p in route_pts}

    game = ops.get_game() if ops else None
    min_pop = getattr(game, 'ai_min_population', 100) if game is not None else 100
    candidate_count = _ai_route_candidate_count(ops)

    rough_candidates = []
    for extend_from_end in (True, False):
        direction = _ai_line_endpoint_direction(route_pts, extend_from_end)
        if direction is None:
            continue
        base = end if extend_from_end else start
        # Candidates come only from qualifying points ahead of this end and within reach.
        candidates = _ai_extension_population_candidates(
            game_map, rng, max(12, candidate_count), base, direction, min_pop=min_pop,
            exclude=route_pt_set,
        )
        for pt, pop in candidates:
            if pop <= 0:
                continue
            target = (float(pt[0]), float(pt[1]))
            if (round(target[0], 2), round(target[1], 2)) in route_pt_set:
                continue
            if not _ai_point_in_extension_direction(base, target, direction):
                continue
            dist = math.hypot(target[0] - base[0], target[1] - base[1])
            if dist < 1.0 or dist > 25:
                continue
            est_cost = max(100, int(150 * dist * 0.75))
            if est_cost > spendable:
                continue
            rough_candidates.append((pop / est_cost, target[0], target[1], extend_from_end))
    if not rough_candidates:
        return None
    rough_candidates.sort(key=lambda c: c[0], reverse=True)
    rng.shuffle(rough_candidates[: min(6, len(rough_candidates))])

    from operations import _ai_route_off_street_cost_multiplier

    # Targets already routed and turned down this turn are not routed again.
    tally = _ai_turn_search(ops)
    rejected = tally['rejected_targets'] if tally is not None else set()
    rough_candidates = [c for c in rough_candidates
                        if (line_name, round(c[1], 2), round(c[2], 2), c[3]) not in rejected]
    for _, x, y, extend_from_end in rough_candidates[:_MAX_EXTEND_COST_CALLS + 2]:
        if _ai_turn_time_exceeded(ops):
            break
        rejected.add((line_name, round(x, 2), round(y, 2), extend_from_end))  # dropped on success too: built
        base = end if extend_from_end else start
        target = (float(x), float(y))
        street_route = _ai_route_between_points(
            base, target, game_map, preset_name or '', current_year, osm_pair_route=True,
            avoid_route=route_pts,
        )
        if not street_route or len(street_route) < 2:
            continue
        street_route = [(float(p[0]), float(p[1])) for p in street_route]
        # The router returns base -> target; keep its first vertex unless it is the line end
        # itself, so the join onto the existing line stays on the street.
        if math.hypot(street_route[0][0] - base[0], street_route[0][1] - base[1]) < 0.002:
            street_route = street_route[1:]
        if not street_route:
            continue
        if not _ai_point_near_population_anchor(street_route[-1], target):
            continue
        # Extension points go outward from the line end ("click order"), for either end; the
        # game reverses them itself when prepending to the start of the line.
        additional_points = street_route
        if not additional_points:
            continue
        if not _ai_osm_route_passes_build_rules(
            game_map, [base] + additional_points, current_year, preset_name or '',
            is_bus_line=_line_is_bus(line),
        ):
            continue
        if not _extension_turn_ok(route_pts, additional_points, extend_from_end):
            continue  # would run back toward where the line came from: a new line's job
        from operations import _ai_line_doubles_back, _ai_merged_line_route
        # Same merge the game validates, so both sides judge the same polyline.
        merged_pts = _ai_merged_line_route(route_pts, additional_points, extend_from_end)
        if _ai_line_doubles_back(merged_pts, game_map):
            continue  # the whole line may never double back on itself
        new_tip = _pt(additional_points[-1])
        e_a, e_b = (route_pts[0], new_tip) if extend_from_end else (new_tip, route_pts[-1])
        if (
            _ai_population_at_anchor(game_map, e_a[0], e_a[1]) <= 0
            or _ai_population_at_anchor(game_map, e_b[0], e_b[1]) <= 0
        ):
            continue
        if not _ai_planned_endpoint_station_viable(
            ops, player, game_map, new_tip[0], new_tip[1],
            line_name=line_name, line=line, is_bus_hint=_line_is_bus(line),
        ):
            continue
        conn_pt = base
        full_pts = [conn_pt] + additional_points
        total_len = _route_polyline_length(full_pts) - _route_polyline_length([conn_pt])
        if total_len <= 0:
            total_len = _route_polyline_length(additional_points)
        street_cost_mult = _ai_route_off_street_cost_multiplier(
            game_map, full_pts, current_year, is_bus_line=_line_is_bus(line), skip_osm=True,
        )
        cost = max(100, int(150 * total_len * 0.75 * street_cost_mult))
        cost = _ai_extension_cost(ops, game_map, line_name, additional_points, extend_from_end,
                                  full_pts, preset_name, cost)
        line_profit_now = ops.calc_line_profit(line, current_year) if hasattr(ops, 'calc_line_profit') else 0
        # (what rules it out whatever it adds comes first: the estimate below is the slow part)
        if cost > spendable or cost < 1:
            continue
        if cost > 2000 and not _is_first_game_year(ops, current_year):
            line_obj = (ops.get_map().get_lines_by_name() or {}).get(line_name)
            if line_obj and hasattr(ops, 'calc_line_profit') and (ops.calc_line_profit(line_obj, current_year) or 0) <= 0:
                continue
        # What the extension adds, from the same trip matrix as the real ridership.
        added = _ai_extension_added_revenue(ops, line_name, route_pts, merged_pts, current_year)
        if added is not None:
            # After income tax, less what the longer line costs to keep: its track, its stops and the
            # rent its trains pay on it (no more vehicles).
            added = added * ops.fare_keep_share(player, current_year) - ops.estimate_planned_line_yearly_costs(
                full_pts, current_year, player, is_bus=_line_is_bus(line),
                stop_spacing=_get_ai_station_spacing(line_name, line), extension=True,
                vehicles=len(getattr(line, 'vehicles', None) or []))
        if added is not None and added <= 0:
            continue  # it would not pay for itself
        if require_profit_when_troubled and line_profit_now <= 0:
            if added is None or (added * 7) < (cost * 1.05):
                continue
        if not _ai_osm_route_passes_build_rules(
            game_map, full_pts, current_year, preset_name or '',
            is_bus_line=_line_is_bus(line),
        ):
            continue
        elevation_levels = _get_safe_elevation_levels(full_pts, game_map, preset_name or '', base='street', year=int(ops.get_year()))
        cost_info = {
            'cost': cost, 'length': total_len,
            'points_count': max(1, len(additional_points)),
            'elevation_levels': elevation_levels,
        }
        try:
            result = _ai_submit_build(ops, player, 'extend_line', line_name=line_name, additional_points=additional_points, extend_from_end=extend_from_end, elevation_levels=elevation_levels)
            result['cost'] = cost
            result['line_name'] = line_name
            result['additional_points'] = additional_points
            _add_ai_extension_station(ops, player, line_name, additional_points, extend_from_end)
            return result
        except Exception:
            continue
    return None


def _ai_light_rail_long_enough(game_map, line_name: str, line) -> bool:
    """Light rail lines stay short: True for one no useful extension would keep within its longest."""
    if line is None or _line_is_bus(line) or _ai_line_service_type(line_name, line) != 'light':
        return False
    from ai_specialties import LIGHT_RAIL, route_length_bounds
    longest = route_length_bounds(LIGHT_RAIL, game_map)[1]
    return longest is not None and _route_polyline_length(line.get_route() or []) + 0.5 > longest


def _try_extend_line(ops, player, *args, **kwargs) -> Optional[dict]:
    """Extend an existing line (see _try_extend_line_impl). Targets an extension may not
    reach because the line would run back on itself are remembered for a new line."""
    if _ai_search_enough(ops, player):
        return None  # this turn's searches found enough
    previous = getattr(_AI_EXTENSION_CONTEXT, 'player', None)
    _AI_EXTENSION_CONTEXT.player = player
    try:
        result = _try_extend_line_impl(ops, player, *args, **kwargs)
    finally:
        _AI_EXTENSION_CONTEXT.player = previous
    tally = _ai_turn_search(ops)
    if tally is not None and result:
        tally['found'] += 1
    return result


def _try_extend_line_impl(
    ops,
    player,
    game_map,
    spendable: int,
    current_year: int,
    points_with_pop: list = None,
    rng: random.Random = None,
    preset=None,
    line_names_priority: list = None,
    require_profit_when_troubled: bool = False,
) -> Optional[dict]:
    """Extend an existing line. Uses street polylines if preset provides; else toward high-population points.
    Scores by profit/cost (pop at target / extension cost). Prioritizes extending profitable lines.
    Pre-filters by rough score to avoid expensive calculate_extend_cost calls.
    points_with_pop: optional pre-fetched list from run_ai_turn (avoids redundant sort on large maps).
    rng: optional per-player RNG for differentiation.
    preset: optional pre-loaded map preset (avoids repeated load_map_preset)."""
    if not ai_capital_spending_allowed_vs_idle(ops, player, spendable):
        return None
    map_lines = game_map.get_lines_by_name() if hasattr(game_map, 'get_lines_by_name') else {}
    build_queue = ops.get_build_queue()
    queue_line_names = set()
    for b in build_queue:
        d = b.get('data', {})
        n = d.get('name') or d.get('line_name')
        if n:
            queue_line_names.add(n)

    def _pt(p):
        if isinstance(p, (list, tuple)) and len(p) >= 2:
            return (float(p[0]), float(p[1]))
        return (getattr(p, 'x', 0), getattr(p, 'y', 0))

    rng = rng or random.Random()
    if points_with_pop is None:
        points_with_pop = _get_population_points_sorted_by_population(game_map, max_points=_MAX_EXTEND_POINTS)
    if not points_with_pop:
        return None

    preset_name = getattr(game_map, 'map_preset_name', None)
    if preset_name and preset is None:
        try:
            from map_preset_loader import load_map_preset
            preset = load_map_preset(preset_name)
        except Exception:
            pass
    years_from_start = _years_from_game_start(ops, current_year)

    # Sort lines by profit; add per-player noise so different AIs extend different lines first
    line_names = player.get_line_names()
    line_profits = {}
    for ln in line_names:
        line = map_lines.get(ln)
        if line:
            profit = ops.calc_line_profit(line, current_year)
            noise = rng.uniform(-0.1, 0.1) * max(100, abs(profit))
            line_profits[ln] = profit + noise
    line_names_sorted = sorted(line_names, key=lambda ln: line_profits.get(ln, 0), reverse=True)
    if line_names_priority:
        pri = [ln for ln in line_names_priority if ln in line_names_sorted]
        rest = [ln for ln in line_names_sorted if ln not in pri]
        line_names_sorted = pri + rest

    from game_presets import AI_SEARCH_MAX_FAILED_EXTENSIONS_PER_LINE
    tally = _ai_turn_search(ops)
    failed_extend = tally['failed_extend'] if tally is not None else {}
    # Lines whose extension search already found nothing this turn are not searched again.
    line_names_sorted = [ln for ln in line_names_sorted
                         if failed_extend.get(ln, 0) < AI_SEARCH_MAX_FAILED_EXTENSIONS_PER_LINE
                         and not getattr(map_lines.get(ln), 'duplicate_of', None)
                         and not _ai_light_rail_long_enough(game_map, ln, map_lines.get(ln))]
    for line_name in line_names_sorted[:_MAX_EXTEND_LINES]:
        line = map_lines.get(line_name)
        if not line or line_name in queue_line_names:
            continue
        if _line_is_ferry(line):
            continue  # Ferries are short water crossings only — never extend along streets.
        if _line_is_bus(line):
            route = list(ops.get_line_route(line) or []) if line else []
        else:
            route = list(ops.get_line_route_including_extensions(line_name) or [])
        if not route or len(route) < 2:
            continue

        route_pts = {(_pt(p)[0], _pt(p)[1]) for p in route}
        start, end = _pt(route[0]), _pt(route[-1])

        # OSM: score population targets and street-route from the line end (same principle as new lines).
        if preset_name and preset and hasattr(preset, 'get_road_segment_points_for_ai'):
            pop_result = _try_osm_extend_via_population_targets(
                ops, player, game_map, line_name, line, route, spendable, current_year,
                points_with_pop, rng, preset_name,
                require_profit_when_troubled=require_profit_when_troubled,
            )
            if pop_result:
                return pop_result
            failed_extend[line_name] = failed_extend.get(line_name, 0) + 1

        # Fallback: preset road-extension polylines from the current endpoint.
        if preset_name:
            try:
                from map_preset_loader import get_preset_road_extension_points
                for extend_from_end in (True, False):
                    base = end if extend_from_end else start
                    other = start if extend_from_end else end
                    max_neighbor = (
                        AI_BUS_NEIGHBOR_STREET_MAX_GAP_GRID
                        if _line_is_bus(line)
                        else AI_RAIL_NEIGHBOR_STREET_MAX_GAP_GRID
                    )
                    exclude_roads = None
                    chain_depth = 0
                    ext_max_pts = 8
                    if years_from_start >= 2:
                        ext_max_pts = 12
                        try:
                            from map_preset_loader import get_preset_geo_feature_name_for_line_naming
                            on_street = get_preset_geo_feature_name_for_line_naming(
                                preset_name, game_map, base[0], base[1], current_year, max_distance_m=60.0,
                            )
                            if on_street:
                                exclude_roads = frozenset([str(on_street)])
                                chain_depth = 1
                        except Exception:
                            pass
                    road_pts = get_preset_road_extension_points(
                        preset_name, game_map, base, other, current_year, extend_from_end,
                        max_points=ext_max_pts,
                        prefer_bridges=True,
                        preset=preset,
                        exclude_road_names=exclude_roads,
                        _chain_depth=chain_depth,
                        max_neighbor_street_gap_grid=max_neighbor,
                    )
                    if len(road_pts) >= 2:
                        conn_pt = end if extend_from_end else start
                        conn_path = [conn_pt] + list(road_pts) if extend_from_end else list(road_pts) + [conn_pt]
                        conn_path = _ai_normalize_route_water_crossings(
                            conn_path, game_map, preset_name, current_year,
                        )
                        if len(conn_path) < 2:
                            continue
                        # Click order (outward from the attach end) for both ends.
                        additional_points = conn_path[1:] if extend_from_end else list(reversed(conn_path[:-1]))
                        if len(additional_points) < 1:
                            continue
                        if not _ai_osm_route_passes_build_rules(
                            game_map, conn_path, current_year, preset_name,
                            is_bus_line=_line_is_bus(line),
                        ):
                            continue  # old road-extension polylines can contain off-street jumps
                        # Check 145-degree max turn: extension must not turn more than 145 degrees.
                        if not _extension_turn_ok(route, additional_points, extend_from_end):
                            continue
                        # Build full route to check for self-overlap (extension looping back)
                        route_pts = [_pt(p) for p in route]
                        add_pts = [_pt(ap) for ap in additional_points]
                        from operations import _ai_merged_line_route
                        full_pts = _ai_merged_line_route(route_pts, add_pts, extend_from_end)
                        try:
                            from operations import _ai_line_doubles_back
                            if _ai_line_doubles_back(full_pts, game_map):
                                continue
                        except ImportError:
                            pass
                        if extend_from_end:
                            e_a, e_b = route_pts[0], add_pts[-1]
                        else:
                            e_a, e_b = add_pts[-1], route_pts[-1]
                        if (
                            _ai_population_near_point(game_map, e_a[0], e_a[1]) <= 0
                            or _ai_population_near_point(game_map, e_b[0], e_b[1]) <= 0
                        ):
                            continue
                        new_tip = add_pts[-1]
                        # Keep going the way the line was going.
                        heading = _ai_line_endpoint_direction(route_pts, extend_from_end)
                        if heading is not None and not _ai_point_in_extension_direction(
                            route_pts[-1] if extend_from_end else route_pts[0], new_tip, heading,
                        ):
                            continue
                        if not _ai_planned_endpoint_station_viable(
                            ops, player, game_map, new_tip[0], new_tip[1],
                            line_name=line_name, line=line,
                            is_bus_hint=_line_is_bus(line),
                        ):
                            continue
                        from operations import _ai_route_fully_follows_streets, _ai_route_off_street_cost_multiplier
                        total_len = sum(
                            math.hypot(additional_points[i+1][0]-additional_points[i][0],
                                       additional_points[i+1][1]-additional_points[i][1])
                            for i in range(len(additional_points)-1)
                        )
                        conn_pt = end if extend_from_end else start
                        full_pts = [conn_pt] + additional_points
                        street_cost_mult = _ai_route_off_street_cost_multiplier(
                            game_map, full_pts, current_year, is_bus_line=_line_is_bus(line),
                            skip_osm=True,
                        )
                        cost = max(100, int(150 * total_len * 0.75 * street_cost_mult))
                        cost = _ai_extension_cost(ops, game_map, line_name, additional_points, extend_from_end,
                                                  full_pts, preset_name, cost)
                        line_profit_now = ops.calc_line_profit(line, current_year) if hasattr(ops, 'calc_line_profit') else 0
                        if require_profit_when_troubled and line_profit_now <= 0:
                            try:
                                gsy = _game_start_year(ops)
                                full_len = _route_polyline_length(full_pts)
                                pop_a = _ai_population_near_point(game_map, e_a[0], e_a[1])
                                pop_b = _ai_population_near_point(game_map, e_b[0], e_b[1])
                                est_profit = _estimate_line_profit(pop_a, pop_b, max(0.1, full_len), 1, current_year, game_start_year=gsy)
                                payback = 7
                                if est_profit <= 0 or (est_profit * payback) < (cost * 1.05):
                                    continue
                            except Exception:
                                continue
                        if cost <= spendable and cost >= 1:
                            if _line_is_bus(line):
                                from operations import _route_has_off_street_bus_segment
                                if _route_has_off_street_bus_segment(
                                    game_map, full_pts, skip_osm=True, current_year=current_year,
                                ):
                                    continue
                            elif not _ai_route_fully_follows_streets(
                                game_map, full_pts, current_year, skip_osm=True,
                            ):
                                if cost > spendable * 0.65:
                                    continue
                            # Do not extend if it would net lose: skip large cost on unprofitable lines
                            if cost > 2000 and not _is_first_game_year(ops, current_year):
                                line_obj = (ops.get_map().get_lines_by_name() or {}).get(line_name)
                                if line_obj and hasattr(ops, 'calc_line_profit') and (ops.calc_line_profit(line_obj, current_year) or 0) <= 0:
                                    continue
                            elevation_levels = _get_safe_elevation_levels(full_pts, game_map, preset_name or '', base='street', year=int(ops.get_year()))
                            cost_info = {'cost': cost, 'length': total_len, 'points_count': len(additional_points)-1, 'elevation_levels': elevation_levels}
                            try:
                                result = _ai_submit_build(ops, player, 'extend_line', line_name=line_name, additional_points=additional_points, extend_from_end=extend_from_end, elevation_levels=elevation_levels)
                                result['cost'] = cost
                                result['line_name'] = line_name
                                result['additional_points'] = additional_points
                                _add_ai_extension_station(ops, player, line_name, additional_points, extend_from_end)
                                return result
                            except Exception:
                                pass
            except Exception:
                pass
        if preset_name and preset and hasattr(preset, 'get_road_segment_points_for_ai'):
            continue  # OSM maps: no straight population-chord extension fallback

        # Standard maps: score population targets and route (non-OSM chord/street hybrid below).
        rough_candidates = []
        for (x, y), pop in points_with_pop:
            if pop <= 0:
                continue
            pt = (float(x), float(y))
            if pt in route_pts:
                continue
            dist_end = math.hypot(end[0] - x, end[1] - y)
            dist_start = math.hypot(start[0] - x, start[1] - y)
            dist = min(dist_end, dist_start)
            if dist < 2 or dist > 25:
                continue
            # Only targets ahead of the end they would extend (the way the line was going).
            from_end = dist_end <= dist_start
            heading = _ai_line_endpoint_direction([_pt(p) for p in route], from_end)
            if heading is not None and not _ai_point_in_extension_direction(
                end if from_end else start, pt, heading,
            ):
                continue
            est_cost = max(100, int(150 * dist))
            if est_cost > spendable:
                continue
            rough_score = pop / est_cost
            rough_candidates.append((rough_score, x, y))
        rough_candidates.sort(key=lambda c: c[0], reverse=True)

        # Phase 2: Use est_cost (avoid calculate_extend_cost - max 10s per line/extension)
        best_target = None
        best_score = -1
        for _, x, y in rough_candidates[:_MAX_EXTEND_COST_CALLS]:
            ex, ey = x, y
            extend_from_end = math.hypot(end[0] - ex, end[1] - ey) <= math.hypot(start[0] - ex, start[1] - ey)
            base = end if extend_from_end else start
            dx = ex - base[0]
            dy = ey - base[1]
            d = math.hypot(dx, dy) or 1
            step = min(5, d)
            dist = step
            cost = max(100, int(150 * dist))
            if cost > spendable or cost < 1:
                continue
            pop = next((p for (px, py), p in points_with_pop if (px, py) == (x, y)), 0)
            score = pop / cost if cost > 0 else 0
            if score > best_score:
                best_score = score
                best_target = (x, y)

        if not best_target:
            continue

        ex, ey = best_target
        extend_from_end = math.hypot(end[0] - ex, end[1] - ey) <= math.hypot(start[0] - ex, start[1] - ey)
        base = end if extend_from_end else start
        base_pt = (float(base[0]), float(base[1]))
        street_route = _ai_route_between_points(
            base_pt, (float(ex), float(ey)), game_map, preset_name or '', current_year,
        )
        if not street_route or len(street_route) < 2:
            continue
        # Click order: outward from the attach end, for either end of the line.
        additional_points = [(float(p[0]), float(p[1])) for p in street_route[1:]]
        if not additional_points:
            continue
        if not _extension_turn_ok(route, additional_points, extend_from_end):
            continue
        from operations import _ai_merged_line_route
        merged_pts = _ai_merged_line_route([_pt(p) for p in route], additional_points, extend_from_end)
        try:
            from operations import _ai_line_doubles_back
            if _ai_line_doubles_back(merged_pts, game_map):
                continue
        except Exception:
            pass
        m0, m1 = merged_pts[0], merged_pts[-1]
        if _ai_population_near_point(game_map, m0[0], m0[1]) <= 0 or _ai_population_near_point(game_map, m1[0], m1[1]) <= 0:
            continue
        seg_elev = _get_safe_elevation_levels(
            [base_pt] + additional_points,
            game_map, preset_name or '', base='street', year=int(ops.get_year()),
        )
        elevation_levels = seg_elev
        full_len = _route_polyline_length(
            [base_pt] + additional_points,
        )
        cost = max(100, int(150 * full_len * 0.75))
        cost = _ai_extension_cost(ops, game_map, line_name, additional_points, extend_from_end,
                                  [base_pt] + additional_points, preset_name, cost)
        cost_info = {
            'cost': cost, 'length': full_len,
            'points_count': max(1, len(additional_points)),
            'elevation_levels': elevation_levels,
        }
        if cost > spendable or cost < 1:
            continue
        try:
            result = _ai_submit_build(ops, player, 'extend_line', line_name=line_name, additional_points=additional_points, extend_from_end=extend_from_end, elevation_levels=elevation_levels)
            result['cost'] = cost
            result['line_name'] = line_name
            result['additional_points'] = additional_points
            return result
        except Exception:
            pass
    return None


def _ai_fire_idle_workers(ops, player) -> list:
    """Let go of workers a company losing money is not using: lawyers not drafting laws,
    engineers without a train to drive (construction workers stay for the lines it builds, and
    maintenance workers draw no yearly pay). Returns the fire_workers results."""
    from worker import ENGINEER, LAWYER
    if ops is None or not hasattr(ops, 'fire_workers') or not hasattr(ops, 'get_max_fireable_workers'):
        return []
    idle = {}
    try:
        idle[LAWYER.name] = int(ops.get_player_available_lawyer_count(player) or 0)
    except Exception:
        pass
    try:
        idle[ENGINEER.name] = int(player.get_engineer_count() or 0) - int(ops.get_player_assigned_trainsets_count(player) or 0)
    except Exception:
        pass
    out = []
    for name, count in idle.items():
        count = min(int(count), int(ops.get_max_fireable_workers(player, name) or 0))
        if count <= 0:
            continue
        try:
            r = ops.submit_move(player, 'fire_workers', worker_type_name=name, quantity=count)
        except Exception:
            continue
        if isinstance(r, dict) and r.get('success'):
            out.append(r)
    return out


def _ai_sale_line_pays(ops, player, line, current_year: int) -> bool:
    """True when a line for sale is worth having: not one this company gave up itself, and
    expected to make money where it runs."""
    if getattr(line, 'name', None) in (getattr(player, '_ai_given_up_lines', None) or ()):
        return False
    route = line.get_route() if hasattr(line, 'get_route') else []
    if len(route or []) < 2 or len(line.get_stations() or []) < 2:
        return False
    if _line_is_ferry(line):
        return True   # (judged by the ferry checks of the buyer's specialty)
    length = _route_polyline_length(route)
    return _estimate_line_profit(
        1, 1, length, 0, current_year, game_start_year=_game_start_year(ops), ops=ops,
        route_points=[(float(p[0]), float(p[1])) for p in route], player=player, is_bus=_line_is_bus(line),
    ) > 0


def _ai_note_given_up_line(player, line_name: str) -> None:
    """Remember a line the company let go, so it does not buy it back."""
    names = getattr(player, '_ai_given_up_lines', None)
    if names is None:
        names = player._ai_given_up_lines = set()
    names.add(line_name)


def _try_buy_marketplace(
    ops,
    player,
    current_year: int,
    spendable: int,
    focus: str,
    rng=None,
    line_only: bool = False,
    allow_rolling_stock: bool = False,
    prefer_player_sold_lines: bool = False,
) -> Optional[dict]:
    """Buy best value item from marketplace. Vehicle-agnostic.
    When rng is provided, chance to buy increases by 1% per % the item is off (discount_percent).
    line_only: if True, only consider marketplace lines (for AIs with no network yet).
    allow_rolling_stock: when True, may buy trainsets even in early years if lines need vehicles.
    prefer_player_sold_lines: after Public TA forms, prioritize lines listed by other players.
    A company losing money buys nothing here (its cash goes to building lines), except vehicles
    its lines need (allow_rolling_stock)."""
    if getattr(player, '_ai_losing_money', False) and not allow_rolling_stock:
        return None
    yfs = _years_from_game_start(ops, current_year)
    cash = ops.get_player_money(player)
    public_ta = ops.get_public_ta() if hasattr(ops, 'get_public_ta') else None
    public_ta_active = bool(public_ta and getattr(public_ta, 'established', False))
    if prefer_player_sold_lines or public_ta_active:
        prefer_player_sold_lines = True
    if not line_only and not allow_rolling_stock and yfs <= 8:
        return None
    if not line_only and allow_rolling_stock and spendable < _inflate_econ(ops, current_year, 800):
        return None
    if not line_only and yfs <= 10 and not allow_rolling_stock and not prefer_player_sold_lines:
        # Marketplace-focused AIs should actually shop before they accumulate inflated cash reserves.
        min_cash = _inflate_econ(ops, current_year, 35000 if focus == 'marketplace' else 80000)
        if cash < min_cash:
            return None
    if prefer_player_sold_lines and line_only and spendable < _inflate_econ(ops, current_year, 1200):
            return None
    marketplace = ops.game.get_marketplace()
    items = marketplace.get_available_items(current_year) if hasattr(marketplace, 'get_available_items') else []
    if not items:
        return None

    from line import Line
    from vehicle import Trainset, Locomotive, Railcar, Ferry, Bus, is_multiple_unit
    from marketplace import SaleItem

    # Vehicles must be usable on at least one built line; never buy vehicles with zero lines.
    # (Buying a marketplace Line is allowed regardless.)
    game_map = ops.get_map() if hasattr(ops, 'get_map') else None
    map_lines = (game_map.get_lines_by_name() or {}) if game_map and hasattr(game_map, 'get_lines_by_name') else {}
    player_line_names = list(player.get_line_names() or [])
    has_lines = len(player_line_names) > 0
    has_bus_line = False
    has_rail_line = False
    if has_lines:
        from line import Ferry as FerryLine, Bus as BusLine
        for ln in player_line_names:
            lobj = map_lines.get(ln)
            if lobj is None or isinstance(lobj, FerryLine):
                continue
            if isinstance(lobj, BusLine):
                has_bus_line = True
            elif isinstance(lobj, Line):
                has_rail_line = True

    wanted_rail_classes = set()
    for ln in player_line_names:
        lobj = map_lines.get(ln)
        if lobj is not None and not _line_is_bus(lobj) and not _line_is_ferry(lobj):
            wanted_rail_classes.add(_ai_line_vehicle_class(ln, lobj))

    best_sale = None
    best_score = -1
    best_unit_size = None

    for item in items:
        sale_item = item if isinstance(item, SaleItem) else None
        if not sale_item:
            continue
        vehicle = sale_item.get_item()
        if line_only and not isinstance(vehicle, Line):
            continue
        price = sale_item.get_price(current_year)
        unit_size = None
        if is_multiple_unit(vehicle):
            # A multiple unit is bought whole: judged as the largest one the AI can pay for.
            choice = _ai_multiple_unit_choice(ops, player, sale_item, spendable)
            if choice is None:
                continue
            unit_size, price, vehicle = choice
        if price > spendable or price < 1:
            continue
        if isinstance(vehicle, Line) and not _ai_sale_line_pays(ops, player, vehicle, current_year):
            continue
        # Compatibility gates:
        # - Never buy a vehicle if we have no lines.
        # - Only buy a vehicle type that can be used on existing line types.
        if not isinstance(vehicle, Line):
            if not has_lines:
                continue
            if isinstance(vehicle, (Trainset, Locomotive, Railcar)) and not has_rail_line:
                continue
            if isinstance(vehicle, Bus) and not has_bus_line:
                continue
            if isinstance(vehicle, Ferry):
                continue   # (bought for the line it will run on: _ai_buy_road_or_water_vehicle)
            # Rolling stock is bought for profit, not capacity: every trainset costs
            # maintenance, fuel and tax each year whether or not it carries anyone.
            if isinstance(vehicle, Trainset) and not _ai_trainset_purchase_pays(
                ops, player, vehicle, price, current_year,
            ):
                continue
            if isinstance(vehicle, (Locomotive, Railcar)):
                continue  # loose locomotives/railcars are not used by AI lines; skip the cost
            if isinstance(vehicle, (Bus, Ferry)):
                # Only for a bus/ferry line that has no vehicle yet, and never with a spare one waiting.
                cls, attr = (Bus, 'buses') if isinstance(vehicle, Bus) else (Ferry, 'ferries')
                if _ai_spare_road_or_water_vehicle(player, game_map, attr, cls) is not None:
                    continue
                want_line = BusLine if isinstance(vehicle, Bus) else FerryLine
                if not any(
                    isinstance(map_lines.get(ln), want_line)
                    and not getattr(map_lines.get(ln), 'vehicles', None)
                    for ln in player_line_names
                ):
                    continue
        score = 0
        seller = sale_item.get_seller() if hasattr(sale_item, 'get_seller') else None
        if isinstance(vehicle, Line):
            score = (500 if focus == 'marketplace' else 0) + 300 - price // 100
            if prefer_player_sold_lines and seller and seller not in ('Unowned', 'Manufacturer'):
                score += 900
        elif isinstance(vehicle, Trainset):
            cap = getattr(vehicle, 'capacity', 0) or (sum(getattr(c, 'capacity', 0) for c in getattr(vehicle, 'cars', [])) if hasattr(vehicle, 'cars') else 0) or 50
            score = cap * 2 - price // 100 + (200 if focus == 'marketplace' else 0)
            from ai_specialties import _rail_vehicle_class
            if _rail_vehicle_class(vehicle) in wanted_rail_classes:
                score += 500  # the kind of train this company's lines run
        elif isinstance(vehicle, (Locomotive, Railcar, Ferry, Bus)):
            score = (getattr(vehicle, 'capacity', 0) or 50) - price // 100
        else:
            continue
        if score > best_score:
            best_score = score
            best_sale = sale_item
            best_unit_size = unit_size

    if best_sale:
        # Chance to buy increases by 1% per % the item is off (e.g. 20% off -> +20% chance)
        if rng is not None:
            discount_pct = getattr(best_sale, 'discount_percent', 0) or 0
            buy_chance = min(1.0, 0.5 + discount_pct / 100.0)
            if focus == 'marketplace':
                buy_chance = min(1.0, buy_chance + 0.32)
            if prefer_player_sold_lines and isinstance(best_sale.get_item(), Line):
                buy_chance = min(1.0, buy_chance + 0.35)
            if rng.random() >= buy_chance:
                return None
        try:
            item = best_sale.get_item()
            if isinstance(item, Line):
                line = ops.submit_move(player, 'buy_line', sale_item=best_sale)
                if line:
                    return {'item': 'line', 'line': line.name, 'price': best_sale.get_price(current_year)}
            else:
                result = ops.submit_move(player, 'buy_vehicle', sale_item=best_sale, unit_size=best_unit_size)
                return result
        except Exception:
            pass
    return None


def _ai_usable_unassigned_trainsets(ops, player, game_map) -> list:
    """Unassigned trainsets that can actually run on one of the player's lines waiting for
    its first train (same readiness rule as everywhere else)."""
    unassigned = list(ops.get_unassigned_trainsets(player) or []) if ops else []
    if not unassigned:
        return []
    map_lines = (game_map.get_lines_by_name() or {}) if game_map else {}
    lines_needing = [
        ln for ln in player.get_line_names()
        if _line_needs_trainset_assignment(map_lines, ln, ops=ops, player=player)
    ]
    if not lines_needing:
        return []
    return [ts for ts in unassigned if _pick_best_line_for_trainset(ops, player, ts, lines_needing)]


def _ai_has_pending_trainset_assignment(ops, player, game_map) -> bool:
    """True when an unassigned trainset can be assigned to a ready line that has no train."""
    return bool(_ai_usable_unassigned_trainsets(ops, player, game_map))


def _try_rent_engineer_for_assignment(
    ops, player, current_year: int, spendable: int, game_map, *, for_additional_trainset: bool = False,
) -> Optional[dict]:
    """Rent one engineer when this turn will assign an unassigned trainset: to a line's first
    train, or (``for_additional_trainset``) to an extra train the caller found profitable."""
    from worker import ENGINEER

    if not for_additional_trainset and not _ai_has_pending_trainset_assignment(ops, player, game_map):
        return None
    if hasattr(ops, 'player_has_active_worker_strike') and ops.player_has_active_worker_strike(player):
        return None
    assigned_ts = int(ops.get_player_assigned_trainsets_count(player) if hasattr(ops, 'get_player_assigned_trainsets_count') else 0)
    engineers_have = int(player.get_engineer_count() or 0)
    if assigned_ts < engineers_have:
        return None
    cost = ops.calculate_worker_rental_cost(ENGINEER, 1, current_year)
    if cost > spendable:
        return None
    try:
        ops.submit_move(player, 'rent_workers', worker_type=ENGINEER, quantity=1)
        return {'worker': ENGINEER.name, 'quantity': 1}
    except Exception:
        return None


def _ai_assign_move(ops, player, kind: str, line_name: str = None, vehicle=None, trainset=None):
    """Put a vehicle on a line (the 'assign_vehicle' / 'assign_trainset' move), hiring an engineer
    first when it needs one: every vehicle on a line needs an engineer. None goes on a line still
    being built: it would run (and cost) along a stretch that joins no two stations."""
    v = vehicle if vehicle is not None else trainset
    if any(b.get('type') == 'line' and (b.get('data') or {}).get('name') == line_name
           for b in ops.get_build_queue() or []):
        raise ValueError(f"{line_name} is still being built")
    try:
        needs = ops.player_vehicles_on_lines(player) >= int(player.get_engineer_count() or 0)
        on_line = any(x is v for line in (ops.get_map().get_lines_by_name() or {}).values()
                      for x in (getattr(line, 'vehicles', None) or []))
    except Exception:
        needs, on_line = False, True
    if needs and not on_line:
        spendable = max(0, int(ops.get_player_money(player)) - 2000)
        _try_rent_engineer_for_assignment(ops, player, ops.get_year(), spendable, ops.get_map(),
                                          for_additional_trainset=True)
        # (a company can be short of more than one: some were drafted, quit or were let go)
        from worker import ENGINEER
        short = ops.player_vehicles_on_lines(player) + 1 - int(player.get_engineer_count() or 0)
        if short > 0 and not ops.player_has_active_worker_strike(player):
            year = ops.get_year()
            while short > 1 and ops.calculate_worker_rental_cost(ENGINEER, short, year) > ops.get_player_money(player):
                short -= 1
            try:
                ops.submit_move(player, 'rent_workers', worker_type=ENGINEER, quantity=short)
            except ValueError:
                pass   # (too few to be had: the assignment below says so)
    if kind == 'trainset':
        return ops.submit_move(player, 'assign_trainset', trainset=v, line_name=line_name)
    return ops.submit_move(player, 'assign_vehicle', vehicle=v, line_name=line_name)


def _ai_workers_to_hire(ops, player, worker_type) -> int:
    """How many workers of a type an AI company may take from those for hire: it leaves
    (CONSTRUCTION/MAINTENANCE)_WORKERS_LEFT_PER_COMPANY for every other company still playing, less
    the ones that company has already."""
    from game_presets import CONSTRUCTION_WORKERS_LEFT_PER_COMPANY, MAINTENANCE_WORKERS_LEFT_PER_COMPANY
    from worker import CONSTRUCTION_WORKER, MAINTENANCE_WORKER
    keep = {CONSTRUCTION_WORKER.name: CONSTRUCTION_WORKERS_LEFT_PER_COMPANY,
            MAINTENANCE_WORKER.name: MAINTENANCE_WORKERS_LEFT_PER_COMPANY}.get(worker_type.name, 0)
    left = 0
    for p in ops.get_players():
        if p is not player and not ops.is_player_eliminated(p):
            rental = p.get_worker_rental(worker_type.name)
            left += max(0, keep - (int(rental.quantity) if rental else 0))
    return max(0, int(ops.marketplace_get_worker_supply(worker_type.name) or 0) - left)


def _try_rent_workers(ops, player, current_year: int, spendable: int) -> Optional[dict]:
    """Rent construction/lawyer workers when builds need them. Engineers are rented separately when assigning trainsets."""
    from worker import CONSTRUCTION_WORKER

    if hasattr(ops, 'player_has_active_worker_strike') and ops.player_has_active_worker_strike(player):
        return None
    game_map = ops.get_map() if hasattr(ops, 'get_map') else None
    map_lines = (game_map.get_lines_by_name() or {}) if game_map else {}
    years_from_start = _years_from_game_start(ops, current_year)
    try:
        summary = ops.get_player_financial_summary(player, current_year) if hasattr(ops, 'get_player_financial_summary') else {}
    except Exception:
        summary = {}
    net_income = summary.get('net', 0) if isinstance(summary, dict) else 0
    has_profitable_line = any(
        ops.calc_line_profit(map_lines.get(ln), current_year) > 0
        for ln in player.get_line_names()
        if map_lines.get(ln)
    )

    build_queue = ops.get_build_queue()
    # Only line jobs need construction workers: stations are put up without them.
    my_line_builds = [
        b for b in build_queue
        if b.get('player') == player and b.get('type') in ('line', 'line_extension', 'line_repair', 'line_upgrade')
    ]
    construction_have = player.get_construction_worker_count()
    # Enough of them to finish every section of the lines in AI_LINE_BUILD_YEARS: a worker does a unit
    # of work a year, so more workers for fewer years cost little more, and the line earns sooner (it
    # takes no trains, and pays upkeep for what is built, until its last section is done).
    from game_presets import AI_LINE_BUILD_CREW_MAX, AI_LINE_BUILD_YEARS
    max_usable_construction = sum(
        max(1, int(math.ceil(float(b.get('work_remaining') or 0) / AI_LINE_BUILD_YEARS - 1e-6))) for b in my_line_builds)
    need_construction = min(max(0, max_usable_construction - construction_have),
                            _ai_workers_to_hire(ops, player, CONSTRUCTION_WORKER))

    if need_construction > 0:
        qty = min(need_construction, AI_LINE_BUILD_CREW_MAX)
        while qty > 1 and ops.calculate_worker_rental_cost(CONSTRUCTION_WORKER, qty, current_year) > spendable:
            qty -= 1
        cost = ops.calculate_worker_rental_cost(CONSTRUCTION_WORKER, qty, current_year)
        if cost <= spendable:
            try:
                ops.submit_move(player, 'rent_workers', worker_type=CONSTRUCTION_WORKER, quantity=qty)
                return {'worker': CONSTRUCTION_WORKER.name, 'quantity': qty}
            except Exception:
                pass
        # Fallback: rent 1 if we can't afford all
        cost = ops.calculate_worker_rental_cost(CONSTRUCTION_WORKER, 1, current_year)
        if cost <= spendable:
            try:
                ops.submit_move(player, 'rent_workers', worker_type=CONSTRUCTION_WORKER, quantity=1)
                return {'worker': CONSTRUCTION_WORKER.name, 'quantity': 1}
            except Exception:
                pass

    focus = _normalize_ai_focus(getattr(player, 'ai_focus', None))
    target_lawyers = 0
    if focus == 'lobbying' and years_from_start >= 3:
        target_lawyers = 3 if years_from_start >= 10 else (2 if years_from_start >= 6 else 1)
    elif net_income > 0 or has_profitable_line:
        # Every company keeps a few lawyers to fight lawsuits once it makes money.
        from game_presets import AI_BASE_LAWYERS_BY_YEARS
        for since, count in sorted(AI_BASE_LAWYERS_BY_YEARS.items()):
            if years_from_start >= since:
                target_lawyers = int(count)
    if target_lawyers:
        from worker import LAWYER
        lawyers_have = int(player.get_lawyer_count() or 0)
        if lawyers_have < target_lawyers:
            cost = ops.calculate_worker_rental_cost(LAWYER, 1, current_year)
            if cost <= spendable:
                try:
                    ops.submit_move(player, 'rent_workers', worker_type=LAWYER, quantity=1)
                    return {'worker': LAWYER.name, 'quantity': 1}
                except Exception:
                    pass
    return None


def _ai_leader_dominance(ops, player) -> tuple:
    """(leading rival, how far it leads 0-1) — the rival holding the most money beyond its fair
    share (Operations.player_winning_dominance); (None, 0.0) when no rival is ahead."""
    best, best_d = None, 0.0
    fn = getattr(ops, 'player_winning_dominance', None)
    if not callable(fn):
        return None, 0.0
    for p in ops.get_players() or []:
        if p is player or ops.is_player_eliminated(p):
            continue
        d = float(fn(p) or 0.0)
        if d > best_d:
            best, best_d = p, d
    return best, best_d


def _ai_pick_lobby_targets(ops, player, rng: random.Random, count: int = 1) -> list:
    """Rivals to sue or lobby against; the company that is winning is picked far more often."""
    from game_presets import AI_TARGET_LEADER_MAX_WEIGHT
    others = [
        p for p in (ops.get_players() or [])
        if p is not player and not ops.is_player_eliminated(p)
    ]
    if not others:
        return []
    others.sort(key=lambda p: ops.get_player_money(p), reverse=True)
    # The leader itself goes after second place (the next-richest company).
    if ops.get_player_money(player) >= ops.get_player_money(others[0]):
        return others[:max(1, count)]
    pool = others[: max(1, min(len(others), 3))]
    fn = getattr(ops, 'player_winning_dominance', None)

    def weight(p):
        d = float(fn(p) or 0.0) if callable(fn) else 0.0
        return 1.0 + (AI_TARGET_LEADER_MAX_WEIGHT - 1.0) * d

    picked = []
    candidates = list(pool)
    while candidates and len(picked) < max(1, count):
        choice = rng.choices(candidates, weights=[weight(p) for p in candidates], k=1)[0]
        picked.append(choice)
        candidates.remove(choice)
    return picked


def _ai_has_permanent_tax_cut(ops, player) -> bool:
    reduction = getattr(ops.game, '_permanent_property_tax_reduction', None) or set()
    try:
        return ops.get_player_id(player) in reduction
    except Exception:
        return False


def _ai_draft_and_submit_tax_laws(ops, player) -> list:
    """Every AI company works toward laws that lower its taxes for good: ready drafts are
    submitted to the committee, and while it does not yet have the permanent property tax cut,
    all its idle lawyers draft one (more lawyers, better odds). Returns (action, result) pairs."""
    actions = []
    if not hasattr(ops, 'get_player_drafts') or not hasattr(ops, 'start_law_draft'):
        return actions
    in_progress, ready = ops.get_player_drafts(player)
    for law_type, _year, _lawyers, targets in ready:
        try:
            r = ops.submit_move(player, 'submit_law', law_type=law_type, target_players=targets)
        except Exception:
            continue
        if isinstance(r, dict):
            actions.append(('submit_law', {'law_type': law_type, **r}))
    # Laws worth drafting: the permanent property tax cut until it has it, and a wealth tax cut
    # while its wealth tax is above the lowest rate (the property tax cut first).
    from game_presets import WEALTH_TAX_MIN_RATE
    wanted = []
    if not _ai_has_permanent_tax_cut(ops, player):
        wanted.append('reduce_property_tax_5')
    try:
        if ops.game.wealth_tax_rate(player) > float(WEALTH_TAX_MIN_RATE) + 1e-9:
            wanted.append('reduce_wealth_tax')
    except Exception:
        pass
    # A company earning a lot also has laws drafted against a rival, one at a time.
    aimed = {}
    if _ai_lawfare_level(ops, player) >= 0.5 and not (AI_LAWFARE_LAWS & {law for law, *_r in in_progress}):
        rng = random.Random(int(ops.get_year()) * 1009 + int(ops.get_player_id(player) or 0))
        rivals = _ai_pick_lobby_targets(ops, player, rng, count=1)
        if rivals:
            law = rng.choice(sorted(AI_LAWFARE_LAWS))
            aimed[law] = rivals
            wanted.append(law)
    drafting_types = {law_type for law_type, *_rest in in_progress} | {law_type for law_type, *_rest in ready}
    for law_type in wanted:
        if law_type in drafting_types:
            continue
        drafting = sum(int(n or 1) for _lt, _y, n, _t in ops.get_player_drafts(player)[0])
        # (a company with many lawyers keeps a third of them free for lawsuits)
        lawyers = int(player.get_lawyer_count() or 0)
        idle = lawyers - drafting - (lawyers // 3 if lawyers >= 3 else 0)
        if idle < 1:
            break
        try:
            r = ops.submit_move(player, 'start_law_draft', law_type=law_type,
                                num_lawyers=max(1, idle // 2) if aimed and law_type != wanted[-1] else idle,
                                target_players=aimed.get(law_type) or [player])
        except Exception:
            r = None
        if isinstance(r, dict) and r.get('success'):
            actions.append(('draft_law', {'law_type': law_type, 'lawyers': idle, **r}))
    return actions


def _ai_lobby_option_plan(ops, player, focus: str, gov) -> list:
    """Weighted lobby options for this focus (highest weight first)."""
    available = {o['id']: o for o in ops.get_lobby_options(player)}
    player_id = ops.get_player_id(player)
    if focus == 'lobbying':
        weighted = [
            ('influence_seat', 5.0),
            ('influence_tiebreaker', 4.0),
            ('pass_law', 4.0),
            ('drop_excuse', 3.0),
            ('reduce_property_tax_5', 4.5),
            ('tax_break', 2.0),
            ('one_time_grant', 2.0),
            ('add_lawsuit_excuse', 3.5),
            ('gov_attack', 3.0),
            ('audit_target', 3.0),
            ('worker_protection', 2.0),
            ('increase_property_tax_5', 2.5),
            ('block_funding', 2.0),
            ('area_protection', 2.5),
            ('redirect_funding', 2.0),
        ]
    elif focus == 'balanced':
        weighted = [
            ('drop_excuse', 2.0),
            ('pass_law', 1.5),
            ('influence_seat', 1.2),
            ('tax_break', 1.2),
            ('reduce_property_tax_5', 2.5),
        ]
    else:
        weighted = [('drop_excuse', 1.0), ('reduce_property_tax_5', 1.5), ('tax_break', 0.8)]
    # Attacks on a runaway leader: more weight, and every focus considers them.
    from game_presets import AI_SUE_LEADER_MAX_BOOST
    _leader, dominance = _ai_leader_dominance(ops, player)
    if dominance > 0:
        attacks = {'gov_attack': 3.0, 'audit_target': 3.0, 'add_lawsuit_excuse': 3.5, 'worker_protection': 2.0,
                   'increase_property_tax_5': 2.5, 'block_funding': 2.0}
        boost = 1.0 + (AI_SUE_LEADER_MAX_BOOST - 1.0) * dominance
        present = {o for o, _w in weighted}
        weighted = [(o, w * boost if o in attacks else w) for o, w in weighted]
        if dominance >= 0.3:
            weighted += [(o, w * dominance * boost) for o, w in attacks.items() if o not in present]
    plan = []
    for option_id, weight in weighted:
        if option_id not in available:
            continue
        if option_id == 'reduce_property_tax_5' and _ai_has_permanent_tax_cut(ops, player):
            continue  # already has it
        plan.append((option_id, weight))
    plan.sort(key=lambda item: -item[1])
    return [opt for opt, _w in plan]


# Laws an AI company earning a lot has drafted against a rival (operations.HARMFUL_LAW_TYPES).
AI_LAWFARE_LAWS = frozenset({'gov_attack', 'audit_target', 'increase_property_tax_5', 'worker_protection'})


def _ai_lawfare_level(ops, player) -> float:
    """How hard a company fights with lawyers and lobbies: 0 (no profit last year) to 1 (it made
    AI_LAWFARE_FULL_PROFIT or more)."""
    from game_presets import AI_LAWFARE_FULL_PROFIT
    if getattr(player, '_ai_losing_money', False):
        return 0.0
    net = float(getattr(player, 'last_year_net', 0) or 0)
    return max(0.0, min(1.0, net / max(1.0, float(_inflate_econ(ops, ops.get_year(), AI_LAWFARE_FULL_PROFIT)))))


def _ai_lawfare_budget(ops, player) -> int:
    """What the company still spends this year on lawyers, lawsuits and lobbies: a share of last
    year's profit that grows with that profit (AI_LAWFARE_PROFIT_SHARES), less what it spent."""
    from game_presets import AI_LAWFARE_PROFIT_SHARES
    low, high = AI_LAWFARE_PROFIT_SHARES
    share = low + (high - low) * _ai_lawfare_level(ops, player)
    year, spent = getattr(player, '_ai_lawfare_spent', None) or (None, 0)
    net = 0.0 if getattr(player, '_ai_losing_money', False) else float(getattr(player, 'last_year_net', 0) or 0)
    return int(max(0.0, net) * share) - (int(spent) if year == int(ops.get_year()) else 0)


def _ai_note_lawfare(ops, player, dollars) -> None:
    year, spent = getattr(player, '_ai_lawfare_spent', None) or (None, 0)
    now = int(ops.get_year())
    player._ai_lawfare_spent = (now, (spent if year == now else 0) + max(0, int(dollars or 0)))


def _ai_wage_lawfare(ops, player, rng, focus: str = 'balanced') -> list:
    """A profitable company's lawyers, lawsuits and lobbies of the turn, within its yearly budget for
    them (_ai_lawfare_budget): the more it earned, the more of each. Returns (action, result) pairs."""
    from game_presets import (AI_LAWFARE_CASH_RESERVE, AI_LAWFARE_LAWYER_SHARE, AI_LAWFARE_MAX_LAWYERS,
                              AI_LAWFARE_MOST_LAWSUITS, AI_LAWFARE_MOST_LOBBIES)
    from worker import LAWYER
    level, actions, year = _ai_lawfare_level(ops, player), [], int(ops.get_year())
    if level <= 0:
        return actions

    def money():
        return int(ops.get_player_money(player)) - _inflate_econ(ops, year, AI_LAWFARE_CASH_RESERVE)

    have = int(player.get_lawyer_count() or 0)
    pay = max(1.0, float(LAWYER.get_yearly_cost(year)))
    wanted = min(int(AI_LAWFARE_MAX_LAWYERS),
                 int((_ai_lawfare_budget(ops, player) * float(AI_LAWFARE_LAWYER_SHARE)) / pay))
    hire = min(wanted - have, int(ops.marketplace_get_worker_supply(LAWYER.name) or 0))
    while hire > 0:
        cost = int(ops.calculate_worker_rental_cost(LAWYER, hire, year))
        if cost <= min(money(), _ai_lawfare_budget(ops, player)):
            try:
                ops.submit_move(player, 'rent_workers', worker_type=LAWYER, quantity=hire)
                _ai_note_lawfare(ops, player, cost)
                actions.append(('rent_workers', {'worker': LAWYER.name, 'quantity': hire}))
            except Exception:
                pass
            break
        hire //= 2
    for _ in range(int(round(level * AI_LAWFARE_MOST_LAWSUITS))):
        if min(money(), _ai_lawfare_budget(ops, player)) <= 0:
            break
        before = int(ops.get_player_money(player))
        # (never all of them every year: a small chance each is dropped)
        result = _try_file_lawsuit(ops, player, rng, focus=focus, chance=0.35 + 0.5 * level)
        if result:
            _ai_note_lawfare(ops, player, before - int(ops.get_player_money(player)))
            actions.append(('file_lawsuit', result))
    for _ in range(1 + int(round(level * (AI_LAWFARE_MOST_LOBBIES - 1)))):
        result = _try_lobby(ops, player, money(), focus=focus, rng=rng)
        if not result:
            break
        actions.append(('lobby', result))
    return actions


def _try_file_lawsuit(
    ops, player, rng: random.Random, focus: str = 'balanced', chance: float = None,
) -> Optional[dict]:
    """Sue a rival. ``chance``: how likely it does (None: by focus, and only once the game has run a
    few years)."""
    if not hasattr(ops, 'try_file_lawsuit'):
        return None
    if int(getattr(player, 'get_lawyer_count', lambda: 0)() or 0) <= 0:
        return None
    cy = ops.get_year() if ops else 1830
    yfs = _years_from_game_start(ops, cy)
    # Rivals gang up on a company that is running away with the game: sue more often.
    from game_presets import AI_SUE_LEADER_MAX_BOOST
    _leader, dominance = _ai_leader_dominance(ops, player)
    boost = 1.0 + (AI_SUE_LEADER_MAX_BOOST - 1.0) * dominance
    if chance is not None:
        if yfs < 3 or rng.random() > min(1.0, float(chance) * boost):
            return None
    elif focus == 'lobbying':
        if yfs < 3:
            return None
        if rng.random() > min(1.0, 0.78 * boost):
            return None
    elif focus == 'balanced':
        if yfs < 10 or rng.random() > min(1.0, 0.18 * boost):
            return None
    else:
        if yfs < 14 or rng.random() > min(1.0, 0.10 * boost):
            return None
    targets = _ai_pick_lobby_targets(ops, player, rng, count=1)
    if not targets:
        return None
    defendant = targets[0]
    if chance is not None and (ops.get_player_available_lawyer_count(player)
                               <= ops.get_player_available_lawyer_count(defendant)):
        return None   # (outnumbered: it would probably lose)
    excuse = None
    try:
        if hasattr(ops, 'get_player_lawsuit_excuses'):
            ex = ops.get_player_lawsuit_excuses(player) or []
            excuse = rng.choice(ex) if ex else None
        # A real cause beats any excuse: sue over the noise or smoke the rival's lines make.
        made_up = ''
        import lawsuit_causes
        grounds = sorted(lawsuit_causes.player_conduct_causes(ops.get_map(), defendant, ops.get_year()))
        if grounds:
            excuse, made_up = None, rng.choice(grounds)
        result = ops.submit_move(player, 'file_lawsuit', defendant=defendant, excuse=excuse, made_up_cause=made_up)
        if result and result.get('success', True):
            result['defendant'] = getattr(defendant, 'name', str(defendant))
            return result
    except Exception:
        pass
    return None


def _try_lobby(
    ops,
    player,
    spendable: int,
    focus: str = 'balanced',
    rng: random.Random = None,
) -> Optional[dict]:
    """Attempt lobbying if government available. A company losing money does not lobby."""
    if getattr(player, '_ai_losing_money', False):
        return None
    rng = rng or random.Random()
    cy = ops.get_year() if ops else 1830
    yfs = _years_from_game_start(ops, cy)
    if focus == 'lobbying':
        min_yfs = 3
        spend_frac = 0.72
        base_cap = 9000
    elif focus == 'balanced':
        min_yfs = 8
        spend_frac = 0.45
        base_cap = 5000
    else:
        min_yfs = 12
        spend_frac = 0.35
        base_cap = 4000
    # (one that earns a lot starts sooner and pays more for each)
    level = _ai_lawfare_level(ops, player)
    if yfs < (3 if level >= 0.5 else min_yfs):
        return None
    base_cap = int(base_cap * (1.0 + level))
    gov = ops.get_game().get_government() if hasattr(ops.get_game(), 'get_government') else None
    if not gov:
        return None
    amount = min(_inflate_econ(ops, cy, base_cap), int(spendable * spend_frac))
    # Lobbying is paid for out of profits: within the year's lawfare budget.
    amount = min(amount, _ai_lawfare_budget(ops, player))
    if amount < _inflate_econ(ops, cy, 1000):
        return None
    option_ids = _ai_lobby_option_plan(ops, player, focus, gov)
    if focus == 'lobbying' and len(option_ids) > 1:
        head = option_ids[:6]
        rng.shuffle(head)
        option_ids = head + option_ids[6:]
    for option_id in option_ids:
        if amount > min(_ai_lawfare_budget(ops, player), int(ops.get_player_money(player))):
            break   # (the lobbies that failed used up what it had for them)
        try:
            opt_meta = {o['id']: o for o in ops.get_lobby_options(player)}.get(option_id, {})
            targets = None
            if opt_meta.get('requires_target'):
                n = 2 if opt_meta.get('allows_multi_target') and focus == 'lobbying' else 1
                picked = _ai_pick_lobby_targets(ops, player, rng, count=n)
                if not picked:
                    continue
                if n > 1:
                    targets = picked
                else:
                    targets = picked[0]
            if isinstance(targets, list):
                result = ops.submit_move(player, 'lobby', amount=amount, option_id=option_id, target_players=targets)
            elif targets is not None:
                result = ops.submit_move(player, 'lobby', amount=amount, option_id=option_id, target_player=targets)
            else:
                result = ops.submit_move(player, 'lobby', amount=amount, option_id=option_id)
            _ai_note_lawfare(ops, player, amount)
            if result.get('success'):
                result['amount'] = amount
                result['option_id'] = option_id
                return result
        except Exception:
            continue
    return None

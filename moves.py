"""Moves: the only way a player, human or AI, changes the game.

A player plays by submitting a move: ``submit_move(ops, player, 'set_fare', line=line, fare=0.5)``.
The game checks the move against its own current state and carries it out, or refuses it with a
``MoveError``. Every player is treated the same: the game never takes a caller's earlier
calculations (costs, prices, the year, "already checked" flags); it works them out again itself.
AI players differ only through the difficulty bonuses the game applies to them by rule
(``Operations.get_effective_cost_for_player`` and the like).

Each move names the acting player. A move may only touch what that player owns (its lines,
vehicles, builds, stations on its lines) or what is offered to everyone (marketplace items).

The game's own processes (the year end, finishing builds, events) change the game directly; they
run inside ``game_process(ops)``. With ``ops.strict_moves`` set, calling a game-changing
Operations method outside a move or a game process raises ``MoveError``, so a player that changes
the game behind the game's back is caught.
"""
from __future__ import annotations

import contextlib
import functools
from dataclasses import dataclass, field
from typing import Any, Callable


class MoveError(ValueError):
    """A move the game refuses (not the player's to make, or against the rules)."""


@dataclass
class MoveRecord:
    year: int
    player: str
    kind: str
    ok: bool
    message: str = ''
    args: dict = field(default_factory=dict)


# ---------------------------------------------------------------------------------------------
# Ownership checks (from the game's state, never from the caller)

def _lines(ops) -> dict:
    return ops.get_map_lines() or {}


def _line_of(ops, line) :
    """The game's line object for a line or a line name."""
    if isinstance(line, str):
        obj = _lines(ops).get(line)
        if obj is None:
            raise MoveError(f"No line named '{line}'")
        return obj
    if line is None:
        raise MoveError("No line given")
    return line


def _own_line(ops, player, line):
    obj = _line_of(ops, line)
    name = getattr(obj, 'name', None)
    if name not in (player.get_line_names() or []):
        raise MoveError(f"Line '{name}' is not yours")
    return obj


def _own_line_name(ops, player, line_name: str) -> str:
    """A line name of the player's: a built line, or one it is still building."""
    if line_name in (player.get_line_names() or []):
        return line_name
    for build in ops.get_build_queue() or []:
        if build.get('player') is player and (build.get('data') or {}).get('name') == line_name:
            return line_name
    raise MoveError(f"Line '{line_name}' is not yours")


def _own_trainset(player, trainset):
    if not any(t is trainset for t in (player.get_trainsets() or [])):
        raise MoveError("That trainset is not yours")
    return trainset


def _own_vehicle(player, vehicle):
    pools = [player.get_trainsets() or [], getattr(player, 'buses', None) or [],
             getattr(player, 'ferries', None) or []]
    if not any(v is vehicle for pool in pools for v in pool):
        raise MoveError("That vehicle is not yours")
    return vehicle


def _own_rolling_stock(player, item, pool_name: str):
    if not any(v is item for v in (getattr(player, pool_name, None) or [])):
        raise MoveError("That is not yours")
    return item


def _own_build(ops, player, build_index: int) -> int:
    queue = ops.get_build_queue() or []
    if not isinstance(build_index, int) or not 0 <= build_index < len(queue):
        raise MoveError("No such build")
    if queue[build_index].get('player') is not player:
        raise MoveError("That build is not yours")
    return build_index


def _own_station(ops, player, station):
    if not any(p is player for p in ops._station_players(station)):
        raise MoveError("That station is not on any of your lines")
    return station


def _on_marketplace(ops, sale_item):
    market = ops.get_marketplace()
    items = list(market.get_available_lines() or []) + list(market.get_available_vehicles() or [])
    if not any(i is sale_item for i in items):
        raise MoveError("That is not for sale")
    return sale_item


def _other_player(ops, player, other):
    if other is None or other is player or not any(p is other for p in ops.get_players()):
        raise MoveError("No such other company")
    return other


def _amount(value, *, allow_zero=False) -> int:
    try:
        amount = int(value)
    except (TypeError, ValueError):
        raise MoveError("Not an amount")
    if amount < 0 or (amount == 0 and not allow_zero):
        raise MoveError("The amount must be more than zero")
    return amount


# ---------------------------------------------------------------------------------------------
# The moves. Each takes (ops, player, **arguments) and calls the game with the game's own values.

def _choose_starting_vehicles(ops, player, choices: list):
    return ops.choose_starting_vehicles(player, list(choices or []))


def _create_line(ops, player, name: str, points: list, elevation_levels: list = None,
                 is_ferry_line: bool = False, is_bus_line: bool = False, commuter_rail: bool = False,
                 upgrades: list = None):
    # (no caller cost and no fast path: the game prices and checks the route itself)
    return ops.create_line_complete(name, list(points or []), player, elevation_levels=elevation_levels,
                                    is_ferry_line=bool(is_ferry_line), is_bus_line=bool(is_bus_line),
                                    commuter_rail=bool(commuter_rail), upgrades=list(upgrades or []))


def _extend_line(ops, player, line_name: str, additional_points: list, extend_from_end: bool,
                 elevation_levels: list = None):
    _own_line_name(ops, player, line_name)
    return ops.extend_line_complete(line_name, player, list(additional_points or []), bool(extend_from_end),
                                    elevation_levels=elevation_levels)


def _upgrade_line(ops, player, line_name: str, upgrades: list):
    _own_line(ops, player, line_name)
    return ops.upgrade_line_complete(line_name, player, list(upgrades or []))


def _create_station(ops, player, station_name: str, x: float, y: float, line_names: list,
                    immediate: bool = False):
    for ln in line_names or []:
        _own_line_name(ops, player, ln)
    method = ops.create_station_immediate if immediate else ops.create_station_complete
    return method(station_name, float(x), float(y), player, list(line_names or []))


def _expand_station(ops, player, station, line_name: str):
    _own_line(ops, player, line_name)
    return ops.expand_station_to_line(player, station, line_name)


def _close_station(ops, player, station):
    _own_station(ops, player, station)
    return ops.close_station(player, station)


def _rename_line(ops, player, line, new_name: str):
    return ops.rename_line(_own_line(ops, player, line), new_name)


def _duplicate_line(ops, player, line_name: str, new_name: str, stations: list = None, stretch: tuple = None):
    _own_line(ops, player, line_name)
    return ops.duplicate_line(player, line_name, new_name, stations, stretch)


def _rename_station(ops, player, station, new_name: str):
    _own_station(ops, player, station)
    if ops.station_owned_by_public_ta(station):
        raise MoveError("That station belongs to the Public Transit Authority: only it can rename it")
    return ops.rename_station(station, new_name)


def _sell_line(ops, player, line_name: str):
    _own_line(ops, player, line_name)
    return ops.sell_line_complete(player, line_name)


def _sell_line_segment(ops, player, line_name: str, point_a, point_b):
    _own_line(ops, player, line_name)
    return ops.sell_line_segment_complete(player, line_name, tuple(point_a), tuple(point_b))


def _list_line_for_sale(ops, player, line_name: str):
    _own_line_name(ops, player, line_name)
    return ops.sell_player_line_to_marketplace(player, line_name)


def _buy_line(ops, player, sale_item):
    return ops.buy_line_by_purchase(_on_marketplace(ops, sale_item), player)


def _buy_vehicle(ops, player, sale_item, unit_size: int = None):
    # (the year is the game's, not the caller's)
    return ops.buy_vehicle_complete(_on_marketplace(ops, sale_item), player, ops.get_year(), unit_size=unit_size)


def _buy_favorite_trainset(ops, player, trainset):
    """Another copy, assembled, of a trainset the player owns."""
    return ops.buy_favorite_trainset(player, _own_trainset(player, trainset))


def _assign_trainset(ops, player, trainset, line_name: str):
    _own_trainset(player, trainset)
    _own_line(ops, player, line_name)
    return ops.assign_trainset_to_line(trainset, line_name)


def _unassign_trainset(ops, player, trainset):
    _own_trainset(player, trainset)
    return ops.unassign_trainset_complete(trainset)


def _assign_vehicle(ops, player, vehicle, line_name: str):
    _own_vehicle(player, vehicle)
    _own_line(ops, player, line_name)
    return ops.assign_vehicle_to_line(player, vehicle, line_name)


def _unassign_vehicle(ops, player, vehicle):
    _own_vehicle(player, vehicle)
    return ops.unassign_vehicle_from_line(vehicle)


def _sell_trainset(ops, player, trainset):
    _own_trainset(player, trainset)
    return ops.sell_trainset_for_half_price(trainset, player)


def _sell_vehicle(ops, player, vehicle):
    """Sell a bus, ferry or boat."""
    _own_vehicle(player, vehicle)
    return ops.sell_road_or_water_vehicle_for_half_price(vehicle, player)


def _sell_locomotive(ops, player, locomotive):
    _own_rolling_stock(player, locomotive, 'locomotives')
    return ops.sell_locomotive_for_half_price(locomotive, player)


def _sell_railcar(ops, player, railcar):
    _own_rolling_stock(player, railcar, 'railcars')
    return ops.sell_railcar_for_half_price(railcar, player)


def _sell_to_historical_society(ops, player, item, item_type: str):
    return ops.sell_to_historical_society_complete(item, item_type, player, ops.get_year())


def _assemble_trainset(ops, player, locomotive, railcars: list):
    _own_rolling_stock(player, locomotive, 'locomotives')
    for rc in railcars or []:
        _own_rolling_stock(player, rc, 'railcars')
    return ops.assemble_trainset_complete(player, locomotive, list(railcars or []))


def _add_railcar(ops, player, trainset, railcar):
    _own_trainset(player, trainset)
    _own_rolling_stock(player, railcar, 'railcars')
    return ops.add_railcar_to_trainset_for_player(player, trainset, railcar)


def _remove_railcar(ops, player, trainset, railcar=None, index: int = -1):
    _own_trainset(player, trainset)
    return ops.remove_railcar_from_trainset_for_player(player, trainset, railcar=railcar, index=index)


def _replace_locomotive(ops, player, trainset, new_locomotive):
    _own_trainset(player, trainset)
    _own_rolling_stock(player, new_locomotive, 'locomotives')
    return ops.replace_trainset_locomotive_for_player(player, trainset, new_locomotive)


def _disassemble_trainset(ops, player, trainset):
    """Take a trainset apart: its locomotive and cars go back to the company's yard."""
    _own_trainset(player, trainset)
    if trainset.get_line_assignment() if hasattr(trainset, 'get_line_assignment') else None:
        raise MoveError("Take the trainset off its line first")
    loco = ops.get_trainset_locomotive(trainset)
    cars = list(ops.get_trainset_cars(trainset) or [])
    ops.remove_player_trainset(player, trainset)
    if loco is not None:
        ops.acquire_locomotive_for_player(player, loco)
    for rc in cars:
        ops.acquire_railcar_for_player(player, rc)
    return {'success': True, 'locomotive': loco, 'railcars': cars}


def _modify_station_lines(ops, player, station, add: list = None, remove: list = None):
    """Have a station serve more of the player's lines (one of its own stations, or of the Public
    Transit Authority's), or stop serving some of them."""
    if add and not ops.station_owned_by_public_ta(station) and any(
            p is not player for p in ops._station_players(station)):
        raise MoveError("That station belongs to another company")
    for ln in list(add or []) + list(remove or []):
        _own_line_name(ops, player, ln)
    return ops.modify_station_lines(station, list(add or []), list(remove or []))


def _set_fare(ops, player, line, fare: float):
    obj = _own_line(ops, player, line)
    try:
        fare = float(fare)
    except (TypeError, ValueError):
        raise MoveError("Not a fare")
    if fare < 0:
        raise MoveError("A fare cannot be negative")
    return ops.set_line_fare(obj, fare)


def _set_schedule(ops, player, line, schedule: dict):
    obj = _own_line(ops, player, line)
    clean = {}
    for period, freq in (schedule or {}).items():
        if period not in ('peak', 'off_peak', 'night'):
            raise MoveError(f"No timetable period '{period}'")
        try:
            clean[period] = max(0.0, float(freq or 0))
        except (TypeError, ValueError):
            raise MoveError("Not a frequency")
    return ops.set_line_schedule(obj, clean)


def _set_line_maintenance_workers(ops, player, line_name: str, count: int):
    _own_line(ops, player, line_name)
    return ops.set_line_maintenance_workers(player, line_name, _amount(count, allow_zero=True))


def _rent_workers(ops, player, worker_type, quantity: int):
    """Hire workers from the marketplace: as many as it has, at its price (more when few are
    left), paid at once. The same for every company."""
    qty = _amount(quantity, allow_zero=True)
    if qty == 0:
        return {'success': True, 'rented': 0, 'cost': 0}
    name = getattr(worker_type, 'name', None)
    if not name:
        raise MoveError("No such kind of worker")
    year = ops.get_year()
    supply = int(ops.marketplace_get_worker_supply(name) or 0)
    if qty > supply:
        raise MoveError(f"Only {supply} {name}(s) available. Requested: {qty}.")
    cost = int(ops.calculate_worker_rental_cost(worker_type, qty, year))
    if ops.get_player_money(player) < cost:
        raise MoveError(f"Not enough money. Need ${cost:,} for {qty} {name}(s).")
    ops.rent_workers_for_player(player, worker_type, qty, year)
    ops.marketplace_deduct_worker_supply(name, qty)
    ops.deduct_player_money(player, cost, reason='Worker rental')
    return {'success': True, 'rented': qty, 'cost': cost}


def _fire_workers(ops, player, worker_type_name: str, quantity: int):
    return ops.fire_workers(player, worker_type_name, _amount(quantity, allow_zero=True))


def _set_worker_pay(ops, player, worker_type_name: str, multiplier: float):
    # (always the acting company's pay only)
    return ops.set_worker_salary_multiplier(worker_type_name, float(multiplier), player=player)


def _auto_assign_workers(ops, player):
    return ops.auto_assign_unassigned_workers(player)


def _assign_workers_to_build(ops, player, build_index: int, num_workers: int):
    _own_build(ops, player, build_index)
    return ops.assign_workers_to_build(build_index, _amount(num_workers, allow_zero=True))


def _cancel_build(ops, player, build_index: int):
    _own_build(ops, player, build_index)
    return ops.cancel_build(build_index)


def _reorder_build(ops, player, old_index: int, new_index: int):
    _own_build(ops, player, old_index)
    _own_build(ops, player, new_index)
    return ops.reorder_build_queue(old_index, new_index)


def _take_loan(ops, player, amount: int, years: int = None):
    return ops.take_loan(player, _amount(amount), years)


def _repay_loan(ops, player, index: int, amount: int = None):
    return ops.repay_loan(player, int(index), None if amount is None else _amount(amount))


def _give_money(ops, player, recipient, amount: int):
    return ops.give_money(player, _other_player(ops, player, recipient), _amount(amount))


def _start_law_draft(ops, player, law_type: str, num_lawyers: int = 1, target_players: list = None):
    return ops.start_law_draft(player, law_type, num_lawyers=_amount(num_lawyers), target_players=target_players)


def _submit_law(ops, player, law_type: str, target_player=None, target_players: list = None):
    return ops.submit_law_draft(player, law_type, target_player=target_player, target_players=target_players)


def _lobby(ops, player, amount: int, option_id: str = 'drop_excuse', target_player=None,
           target_players: list = None, seat_index: int = None):
    return ops.try_lobby(player, _amount(amount), option_id=option_id, target_player=target_player,
                         target_players=target_players, seat_index=seat_index)


def _file_lawsuit(ops, player, defendant, excuse=None, made_up_cause: str = ""):
    return ops.try_file_lawsuit(player, _other_player(ops, player, defendant), excuse=excuse,
                                made_up_cause=made_up_cause)


def _merge(ops, player, target):
    """The acting company takes over ``target`` (the game decides whether the target accepts)."""
    return ops.merge_players(player, _other_player(ops, player, target))


def _merge_into_another(ops, player):
    """A company with no lines and no money asks to be taken over by another AI company (the
    game picks the taker and decides whether it accepts)."""
    return ops.try_ai_desperate_merge_no_lines(player)


MOVES: dict[str, Callable] = {
    'choose_starting_vehicles': _choose_starting_vehicles,
    'create_line': _create_line,
    'extend_line': _extend_line,
    'upgrade_line': _upgrade_line,
    'create_station': _create_station,
    'expand_station': _expand_station,
    'close_station': _close_station,
    'rename_line': _rename_line,
    'duplicate_line': _duplicate_line,
    'rename_station': _rename_station,
    'sell_line': _sell_line,
    'sell_line_segment': _sell_line_segment,
    'list_line_for_sale': _list_line_for_sale,
    'buy_line': _buy_line,
    'buy_vehicle': _buy_vehicle,
    'buy_favorite_trainset': _buy_favorite_trainset,
    'assign_trainset': _assign_trainset,
    'unassign_trainset': _unassign_trainset,
    'assign_vehicle': _assign_vehicle,
    'unassign_vehicle': _unassign_vehicle,
    'sell_trainset': _sell_trainset,
    'sell_vehicle': _sell_vehicle,
    'sell_locomotive': _sell_locomotive,
    'sell_railcar': _sell_railcar,
    'sell_to_historical_society': _sell_to_historical_society,
    'assemble_trainset': _assemble_trainset,
    'disassemble_trainset': _disassemble_trainset,
    'modify_station_lines': _modify_station_lines,
    'add_railcar': _add_railcar,
    'remove_railcar': _remove_railcar,
    'replace_locomotive': _replace_locomotive,
    'set_fare': _set_fare,
    'set_schedule': _set_schedule,
    'set_line_maintenance_workers': _set_line_maintenance_workers,
    'rent_workers': _rent_workers,
    'fire_workers': _fire_workers,
    'set_worker_pay': _set_worker_pay,
    'auto_assign_workers': _auto_assign_workers,
    'assign_workers_to_build': _assign_workers_to_build,
    'cancel_build': _cancel_build,
    'reorder_build': _reorder_build,
    'take_loan': _take_loan,
    'repay_loan': _repay_loan,
    'give_money': _give_money,
    'start_law_draft': _start_law_draft,
    'submit_law': _submit_law,
    'lobby': _lobby,
    'file_lawsuit': _file_lawsuit,
    'merge': _merge,
    'merge_into_another': _merge_into_another,
}

# Operations methods that change the game. With ops.strict_moves set they may only run inside a
# move or a game process.
GAME_CHANGING_METHODS = frozenset({
    'acquire_locomotive_for_player', 'choose_starting_vehicles', 'acquire_railcar_for_player', 'acquire_trainset_for_player',
    'add_railcar_to_trainset', 'add_railcar_to_trainset_for_player', 'add_player_money',
    'assemble_trainset_complete', 'assign_trainset_to_line', 'assign_workers_to_build',
    'auto_assign_unassigned_workers', 'buy_line_by_purchase', 'buy_favorite_trainset', 'buy_vehicle_complete', 'cancel_build',
    'close_station', 'create_line_complete', 'create_station_complete', 'create_station_immediate',
    'deduct_player_money', 'duplicate_line', 'expand_station_to_line', 'extend_line_complete', 'fire_workers',
    'merge_players', 'modify_station_lines', 'remove_player_trainset',
    'remove_railcar_from_trainset_for_player', 'rename_line', 'rename_station', 'rent_workers_for_player',
    'repay_loan', 'reorder_build_queue', 'replace_trainset_locomotive_for_player', 'sell_line_complete',
    'sell_line_segment_complete', 'sell_locomotive_for_half_price', 'sell_player_line_to_marketplace',
    'sell_railcar_for_half_price', 'sell_to_historical_society_complete', 'sell_trainset_for_half_price',
    'sell_road_or_water_vehicle_for_half_price',
    'set_line_fare', 'set_line_maintenance_workers', 'set_line_schedule', 'set_worker_salary_multiplier',
    'start_law_draft', 'submit_law_draft', 'take_loan', 'give_money', 'try_file_lawsuit', 'try_lobby',
    'unassign_trainset_complete', 'assign_vehicle_to_line', 'unassign_vehicle_from_line',
    'unassign_trainset_from_line', 'upgrade_line_complete', 'try_ai_desperate_merge_no_lines',
})

# Operations methods that are the game's own processing: they may change the game.
GAME_PROCESS_METHODS = frozenset({
    'advance_year_complete', 'process_end_of_year', 'process_build_queue',
    'apply_natural_disaster_damage', 'public_ta_build_lines', 'public_ta_buy_lines_from_marketplace',
    'try_ai_rescue_merger', '_process_ai_doomed_merges', '_process_ai_ai_merges',
})

MOVE_LOG_LENGTH = 2000


def _depth(ops) -> int:
    return int(ops.__dict__.get('_move_depth', 0) or 0)


@contextlib.contextmanager
def _inside(ops, *, keep_sums: bool = False):
    ops.__dict__['_move_depth'] = _depth(ops) + 1
    if not keep_sums:
        ops.__dict__.pop('_ai_train_sums', None)   # (what the AIs worked out held for the game before it)
    try:
        yield
    finally:
        ops.__dict__['_move_depth'] = _depth(ops) - 1
        if not keep_sums:
            ops.__dict__.pop('_ai_train_sums', None)


def game_process(ops):
    """The game's own processing (year end, builds finishing, events): may change the game."""
    return _inside(ops)


def submit_move(ops, player, kind: str, **args) -> Any:
    """Carry out ``player``'s move ``kind`` (see MOVES) with ``args``. Returns what the game's
    method returns; raises MoveError for a move the game refuses."""
    handler = MOVES.get(kind)
    if handler is None:
        raise MoveError(f"No such move: {kind}")
    if player is not None and hasattr(ops, 'get_effective_player'):
        player = ops.get_effective_player(player)   # (a merged-in player acts for its new company)
    if player is None or not any(p is player for p in ops.get_players()):
        raise MoveError("Only a company in the game can move")
    if ops.is_player_eliminated(player):
        raise MoveError("A company out of the game cannot move")
    unknown = set(args) - set(handler.__code__.co_varnames[2:handler.__code__.co_argcount])
    if unknown:
        raise MoveError(f"Move {kind} takes no {', '.join(sorted(unknown))}")
    record = MoveRecord(int(ops.get_year()), str(ops.get_player_name(player)), kind, False)
    from operations import _AI_PLAN_CHECKS
    from worker import ENGINEER
    plan_token = _AI_PLAN_CHECKS.set(False)   # (a move meets the game's rules, the same for all)
    # (A networked game's server lets the AIs play in a worker thread: the server sets the
    # game's lock here, so one move at a time changes the game.)
    lock = ops.__dict__.get('_move_lock') or contextlib.nullcontext()
    try:
        # (another engineer changes no train's fares or upkeep: the AIs' sums still hold)
        engineers = kind == 'rent_workers' and getattr(args.get('worker_type'), 'name', None) == ENGINEER.name
        with lock, _inside(ops, keep_sums=engineers):
            result = handler(ops, player, **args)
        record.ok = not (isinstance(result, dict) and result.get('success') is False)
        if isinstance(result, dict) and result.get('message'):
            record.message = str(result.get('message'))[:200]
        return result
    except Exception as exc:
        record.message = str(exc)[:200]
        if isinstance(exc, MoveError):
            raise
        raise
    finally:
        _AI_PLAN_CHECKS.reset(plan_token)
        log = ops.__dict__.setdefault('move_log', [])
        log.append(record)
        del log[:-MOVE_LOG_LENGTH]


def install_move_guard(operations_class) -> None:
    """Wrap the game-changing methods so that, with ``strict_moves`` set on an Operations,
    calling one outside a move or a game process raises MoveError."""
    for name in GAME_CHANGING_METHODS:
        method = getattr(operations_class, name, None)
        if method is None or getattr(method, '_move_guarded', False):
            continue

        def make(method=method, name=name):
            @functools.wraps(method)
            def guarded(self, *a, **k):
                if self.__dict__.get('strict_moves') and _depth(self) <= 0:
                    # (kept as well as raised: a caller may swallow the error)
                    import traceback
                    where = ' <- '.join(f"{f.name}:{f.lineno}" for f in traceback.extract_stack(limit=6)[-5:-1][::-1])
                    self.__dict__.setdefault('move_violations', []).append(f"{name} from {where}")
                    raise MoveError(f"{name} changes the game: submit a move instead")
                with _inside(self):
                    return method(self, *a, **k)
            guarded._move_guarded = True
            return guarded
        setattr(operations_class, name, make())
    for name in GAME_PROCESS_METHODS:
        method = getattr(operations_class, name, None)
        if method is None or getattr(method, '_move_guarded', False):
            continue

        def make_process(method=method):
            @functools.wraps(method)
            def process(self, *a, **k):
                with _inside(self):
                    return method(self, *a, **k)
            process._move_guarded = True
            return process
        setattr(operations_class, name, make_process())

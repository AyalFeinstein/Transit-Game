#!/usr/bin/env python3
"""
Game server for GoCommuter multiplayer networking
Uses aiohttp + python-socketio for WebSocket-based communication
"""
import pickle
import base64
from typing import Dict
from aiohttp import web
import itertools
import socketio
from engineio.payload import Payload as _EngineIOPayload
# Over HTTP polling many messages travel in one request (a quick turn sends dozens of moves);
# engine.io refuses requests with more than 16 by default, which would drop those moves.
_EngineIOPayload.max_decode_packets = max(_EngineIOPayload.max_decode_packets, 2000)
import memory_care
memory_care.few_pools()   # (before any thread starts)
from operations import Operations
from game import Game

# Create Socket.IO server
# (A client busy for a while, e.g. loading the map data when a game starts, keeps its seat:
# it has a minute to answer the server's pings instead of 20 seconds.)
sio = socketio.AsyncServer(cors_allowed_origins="*", async_mode='aiohttp', ping_timeout=60)
app = web.Application()
sio.attach(app)

# Game session management
game_sessions: Dict[str, Dict] = {}  # session_id -> {game, ui: Operations, players: {sid: player_id}, ...}

# Game settings (shared across all clients)
from game_presets import STARTING_MONEY as _STARTING_MONEY

game_settings = {
    'map_width': 100,
    'map_height': 75,
    'player_count': 2,
    'player_names': ['Player1', 'Player2'],
    'starting_money': _STARTING_MONEY,
    'worker_replenishment_rate': 1.0,
    # The whole new-game setup as last applied (Apply button) by a client: every window shows it.
    'pregame': None,
}
# True once a client has changed a lobby setting. Until then a connecting client keeps its own
# setup and sends it to the server, instead of being reset to these defaults.
settings_customized = False


# Each state message gets the next number: handlers run as separate tasks, so broadcasts can reach a
# client out of order, and a client ignores a state older than one it already has.
_state_versions = itertools.count(1)


def serialize_game_state(game: Game, ui: Operations = None, year_end_result: dict = None) -> dict:
    """Game state message: the pickled Game (base64), with the server Operations' own state
    (completed builds, news, AI money log, global settings...) when ``ui`` is given and the
    year-end summary after End Year, plus a few summary fields."""
    from network_rpc import pack_game_state
    game_data = pack_game_state(game, ui, year_end_result)
    return {
        'game_data': base64.b64encode(game_data).decode('utf-8'),
        'year': game.get_year(),
        'is_playing': game.is_playing,
        'num_players': len(game.get_players()),
        'active_players': len(game.get_active_players()),
        'state_version': next(_state_versions),
    }


def _session_lock(session: dict):
    """The game's lock: the AIs play in a worker thread while players' moves arrive, so moves,
    the year end and copying the state for the clients take turns on the game."""
    import threading
    lock = session.get('lock')
    if lock is None:
        lock = session['lock'] = threading.RLock()
        # Every move (moves.submit_move) takes it, the AIs' too.
        session['ui'].__dict__['_move_lock'] = lock
    return lock


def _serialized_state(session: dict, year_end_result: dict = None) -> dict:
    """serialize_game_state for a session, under its lock (call off the event loop)."""
    import time
    with _session_lock(session):
        for attempt in range(5):
            try:
                return serialize_game_state(session['game'], session['ui'], year_end_result)
            except RuntimeError:
                # (An AI planning its next move may touch its own notes while they are copied.)
                if attempt == 4:
                    raise
                time.sleep(0.05)


async def session_state(session: dict, year_end_result: dict = None) -> dict:
    """The session's game state message, made in a worker thread so the server keeps answering."""
    import asyncio
    return await asyncio.to_thread(_serialized_state, session, year_end_result)


def _operations_init_parameters() -> frozenset:
    import inspect
    params = inspect.signature(Operations.__init__).parameters
    return frozenset(name for name in params if name not in ('self', 'player_names'))


def build_operations(player_names: list, operations_kwargs: dict) -> Operations:
    """Operations for a new networked game from a client's setup settings (unknown keys ignored)."""
    allowed = _operations_init_parameters()
    kwargs = {k: v for k, v in (operations_kwargs or {}).items() if k in allowed}
    # JSON turns int dict keys into strings
    for key in ('ai_focus_per_player', 'ai_difficulty_per_player', 'ai_specialty_per_player'):
        if isinstance(kwargs.get(key), dict):
            kwargs[key] = {int(k): v for k, v in kwargs[key].items()}
    if 'inflation_rate' in kwargs:
        from inflation_utils import set_inflation_rate_multiplier
        set_inflation_rate_multiplier(kwargs['inflation_rate'])
    return Operations(list(player_names), **kwargs)


def human_seats(game: Game) -> list[int]:
    """Player indices that connected clients play (everyone who is not an AI)."""
    return [i for i, p in enumerate(game.get_players()) if not getattr(p, 'is_ai', False)]


async def start_session(creator_sid: str, player_names: list, operations_kwargs: dict, client_sids: list) -> str:
    """Create a game, seat ``client_sids`` in the human seats and send each its game_created."""
    # Building the map and players takes seconds: off the event loop, so connections stay answered.
    import asyncio
    ui = await asyncio.to_thread(build_operations, player_names, operations_kwargs)
    game = ui.get_game()
    seats = human_seats(game)
    # (Someone may have left while the game was being built.)
    players = dict(zip([c for c in client_sids if c in connected_clients], seats))
    import uuid
    session_id = str(uuid.uuid4())
    game_sessions[session_id] = {
        'game': game,
        'ui': ui,
        'players': players,
        # client id -> seat: a returning client gets its own company back (see _seat_returning_client)
        'seat_owners': {client_ids.get(c, c): pid for c, pid in players.items()},
        'player_names': [p.get_name() for p in game.get_players()],
        'end_year_ready': set(),
        'creator_sid': creator_sid,
    }
    state = await session_state(game_sessions[session_id])
    names = game_sessions[session_id]['player_names']
    all_players = [{'player_id': pid, 'player_name': names[pid], 'connected': True} for pid in players.values()]
    for client_sid, player_id in players.items():
        await sio.enter_room(client_sid, session_id)
        await sio.emit('game_created', {
            'session_id': session_id,
            'player_id': player_id,
            'player_name': names[player_id],
            'game_state': state,
            'all_players': all_players,
        }, room=client_sid)
    print(f"Game {session_id} started: {len(players)} connected player(s), "
          f"{len(names) - len(seats)} AI, map {operations_kwargs.get('map_preset_name') or 'default'}")
    start_ai_in_year_turns(session_id)
    return session_id


# Track all connected clients globally
connected_clients: Dict[str, bool] = {}  # sid -> True, in connection order
# sid -> client id. A client keeps its id across connections (network_client.py stores it), so
# reconnecting puts the player back in their own company.
client_ids: Dict[str, str] = {}


def _connected_players_info(session: dict) -> list:
    names = session['player_names']
    return [{'player_id': pid, 'player_name': names[pid], 'connected': True}
            for pid in session['players'].values()]


async def _send_game_created(sid: str, session_id: str, rejoined: bool = False) -> None:
    """Give a seated client the game (the lobby opens the game window on game_created)."""
    session = game_sessions[session_id]
    player_id = session['players'][sid]
    await sio.emit('game_created', {
        'session_id': session_id,
        'player_id': player_id,
        'player_name': session['player_names'][player_id],
        'game_state': await session_state(session),
        'all_players': _connected_players_info(session),
        'rejoined': rejoined,
    }, room=sid)


async def _seat(sid: str, session_id: str, player_id: int, rejoined: bool) -> None:
    """Seat a connected client as ``player_id`` in a game and send it the game."""
    session = game_sessions[session_id]
    session['players'][sid] = player_id
    owners = session.setdefault('seat_owners', {})
    for cid in [c for c, pid in owners.items() if pid == player_id]:
        del owners[cid]
    owners[client_ids.get(sid, sid)] = player_id
    await sio.enter_room(sid, session_id)
    await sio.emit('player_joined', {
        'player_id': player_id,
        'player_name': session['player_names'][player_id],
        'total_players': len(session['players']),
        'rejoined': rejoined,
    }, room=session_id, skip_sid=sid)
    if session.get('advancing_year'):
        # The game is changing in the year-end thread; send it when the year end is done.
        session.setdefault('awaiting_game', set()).add(sid)
    else:
        await _send_game_created(sid, session_id, rejoined)
    print(f"Player {player_id} ({session['player_names'][player_id]}) "
          f"{'rejoined' if rejoined else 'joined'} game {session_id}")


async def _seat_returning_client(sid: str) -> bool:
    """If this client played in a game that is still running, put it back in its company."""
    cid = client_ids.get(sid)
    if not cid:
        return False
    for session_id, session in reversed(list(game_sessions.items())):  # newest game first
        player_id = session.get('seat_owners', {}).get(cid)
        if player_id is None or player_id in session['players'].values():
            continue
        await _seat(sid, session_id, player_id, rejoined=True)
        return True
    return False


@sio.event
async def connect(sid, environ, auth=None):
    """Handle client connection"""
    print(f"Client connected: {sid}")
    connected_clients[sid] = True
    wanted = auth.get('client_id') if isinstance(auth, dict) else None
    if isinstance(wanted, str) and 8 <= len(wanted) <= 64:
        cid = wanted
        # The same client connecting again (its old connection has not timed out yet): the new
        # connection takes over.
        for old_sid in [s for s, c in client_ids.items() if c == cid and s != sid]:
            await disconnect(old_sid)
            try:
                await sio.disconnect(old_sid)
            except Exception:
                pass
    else:
        import uuid
        cid = uuid.uuid4().hex
    client_ids[sid] = cid
    await sio.emit('connected', {'message': 'Connected to GoCommuter server', 'client_id': cid, 'sid': sid},
                   room=sid)
    # Send current game settings to new client (it keeps its own setup while nobody has changed them)
    await sio.emit('settings_updated', dict(game_settings, _customized=settings_customized), room=sid)
    await _seat_returning_client(sid)
    await _broadcast_lobby()


@sio.event
async def disconnect(sid, *_reason):
    """Handle client disconnection. The game is kept so the player can come back to it."""
    if connected_clients.pop(sid, None) is None and sid not in client_ids:
        return  # already handled (a reconnect took over this connection)
    print(f"Client disconnected: {sid}")
    client_ids.pop(sid, None)
    for session_id, session in list(game_sessions.items()):
        if sid in session['players']:
            player_id = session['players'].pop(sid)
            session.get('awaiting_game', set()).discard(sid)
            player_name = session['game'].get_players()[player_id].get_name()
            await sio.emit('player_left', {
                'player_id': player_id,
                'player_name': player_name
            }, room=session_id)
            # Everyone still here may already be waiting for this player to end the year.
            await _end_year_if_everyone_ready(session_id)
            break
    await _broadcast_lobby()


async def _broadcast_lobby() -> None:
    """Tell every connected window who is connected (before a game starts too): one entry per
    client in connection order, with whether it is already playing in a game."""
    seated = {c for session in game_sessions.values() for c in session['players']}
    clients = [{'id': (client_ids.get(c) or c)[:6], 'sid': c, 'in_game': c in seated} for c in connected_clients]
    try:
        await sio.emit('lobby_players', {'count': len(clients), 'clients': clients,
                                        'game_running': _running_game() is not None}, room=None)
    except Exception as e:
        print(f"Could not send the lobby: {e}")


def _running_game() -> str | None:
    """The newest game somebody is playing (not over yet), or None."""
    for session_id, session in reversed(list(game_sessions.items())):
        if session['players'] and not session['ui'].is_game_over():
            return session_id
    return None


def _free_seats(session: dict) -> list[int]:
    """Human seats nobody plays; seats of players who left stay theirs, so they can come back."""
    taken = set(session['players'].values()) | set(session.setdefault('seat_owners', {}).values())
    return [i for i in human_seats(session['game']) if i not in taken]


_starting_game = False   # (a game is being built: it takes seconds)


async def _start_or_join(sid, player_names: list, operations_kwargs: dict) -> None:
    """Start Game: everyone connected plays one game. While one is being built or played, Start
    Game never makes a second one (a different map): the player joins the one there is."""
    global _starting_game
    if _starting_game:
        return   # (whoever is connected gets that game as soon as it is ready)
    if any(sid in session['players'] for session in game_sessions.values()):
        return   # (a second click)
    running = _running_game()
    if running is not None:
        await _join(sid, running)
    else:
        _starting_game = True
        try:
            started = await _start_for_connected_clients(sid, player_names, operations_kwargs)
        finally:
            _starting_game = False
        if started is not None:
            # Players who connected while the game was being built.
            for c in list(connected_clients):
                if any(c in session['players'] for session in game_sessions.values()):
                    continue
                free = _free_seats(game_sessions[started])
                if not free:
                    break
                await _seat(c, started, free[0], rejoined=False)
    await _broadcast_lobby()


async def _start_for_connected_clients(sid, player_names: list, operations_kwargs: dict):
    if len(player_names) < 2:
        await sio.emit('error', {'message': 'Need at least 2 players'}, room=sid)
        return
    ai_indices = set(operations_kwargs.get('ai_player_indices') or [])
    seat_count = sum(1 for i in range(len(player_names)) if i not in ai_indices)
    seated = {c for session in game_sessions.values() for c in session['players']}
    clients = [c for c in connected_clients if c not in seated]
    if not clients:
        await sio.emit('error', {'message': 'No players connected'}, room=sid)
        return
    if seat_count == 0:
        await sio.emit('error', {
            'message': 'A networked game needs at least one human seat. To watch an all-AI game, '
                       'start it as a local game.',
        }, room=sid)
        return
    if len(clients) > seat_count:
        await sio.emit('error', {
            'message': f'{len(clients)} players are connected but the game has only {seat_count} human seat(s). '
                       'Add players or reduce the number of AI players.',
        }, room=sid)
        return
    # Players take the human seats in the order they connected (as every lobby window shows).
    return await start_session(sid, player_names, operations_kwargs, clients)


async def _join(sid, session_id: str) -> None:
    """Seat a client in a running game: its own company if it played before, else a free seat."""
    session = game_sessions[session_id]
    if sid in session['players']:
        if not session.get('advancing_year'):
            await _send_game_created(sid, session_id, rejoined=True)
        return
    own_seat = session.setdefault('seat_owners', {}).get(client_ids.get(sid))
    if own_seat is not None and own_seat not in session['players'].values():
        await _seat(sid, session_id, own_seat, rejoined=True)
        return
    free = _free_seats(session)
    if not free:
        await sio.emit('error', {
            'message': 'The game running on this server has no free company for you. The player who started '
                       'it can type /addhuman and a name in the chat to add one; then press Start Game '
                       'again to join.',
        }, room=sid)
        return
    await _seat(sid, session_id, free[0], rejoined=False)


@sio.event
async def join_game(sid, data):
    """Join an existing game session: your own company if you played in it before, else a free seat."""
    try:
        session_id = data.get('session_id')
        
        if session_id not in game_sessions:
            await sio.emit('error', {'message': 'Game session not found'}, room=sid)
            return
        
        await _join(sid, session_id)
        await _broadcast_lobby()

    except Exception as e:
        print(f"Error joining game: {e}")
        await sio.emit('error', {'message': str(e)}, room=sid)


@sio.event
async def get_game_state(sid, data):
    """Request current game state"""
    try:
        session_id = data.get('session_id')
        
        if session_id not in game_sessions:
            await sio.emit('error', {'message': 'Game session not found'}, room=sid)
            return
        
        session = game_sessions[session_id]
        game = session['game']
        if session.get('advancing_year'):
            return  # everyone gets the new state (year_advanced) when the year end finishes

        await sio.emit('game_state', {
            'game_state': await session_state(session)
        }, room=sid)
        
    except Exception as e:
        print(f"Error getting game state: {e}")
        await sio.emit('error', {'message': str(e)}, room=sid)


@sio.event
async def player_action(sid, data):
    """A player's action: an Operations call (operations_call) or being ready to end the year (end_year)."""
    try:
        session_id = data.get('session_id')
        action_type = data.get('action_type')
        action_data = data.get('action_data', {})
        
        if session_id not in game_sessions:
            await sio.emit('error', {'message': 'Game session not found'}, room=sid)
            return {'success': False, 'message': 'Game session not found'}
        
        session = game_sessions[session_id]
        
        if sid not in session['players']:
            await sio.emit('error', {'message': 'Not part of this game session'}, room=sid)
            return {'success': False, 'message': 'Not part of this game session'}
        
        player_id = session['players'][sid]
        game = session['game']
        ui = session['ui']
        player = game.get_players()[player_id]
        state = None   # the state after the action (an Operations call makes it with the call)
        # A client sends an unanswered action again after a reconnect: each (client, run, number)
        # is carried out once (the copy is answered with the current state).
        seq, run = data.get('client_seq'), data.get('client_run')
        seq_key = (client_ids.get(sid), run) if isinstance(seq, int) and isinstance(run, str) else None
        done_seqs = session.setdefault('done_client_seqs', {})
        duplicate = seq_key is not None and seq in done_seqs.get(seq_key, ())
        if seq_key is not None and not duplicate:
            # (Each number, not just the highest: a resent older action may arrive after a newer
            # one. Marked at once: a copy may arrive while this one runs.)
            done_seqs.setdefault(seq_key, set()).add(seq)
        
        # All players act simultaneously (no turns).
        if duplicate:
            print(f"{player.get_name()}: {action_type} #{seq} sent again, already done")
            result = {'success': True, 'duplicate': True, 'message': 'Already done.'}

        elif getattr(player, 'is_eliminated', False) and (
                action_type == 'operations_call'
                or (action_type == 'end_year' and player_id not in _year_enders(session))):
            # (Only when no living human is left does a watching player move the years on.)
            # A company that has lost keeps watching the game but can no longer change it.
            result = {'success': False, 'eliminated': True,
                      'message': 'Your company is out of the game: you can watch, but not act.'}

        elif session.get('advancing_year'):
            # The AIs and the year end are running in a worker thread on this game.
            result = {'success': False, 'message': 'The year is ending; please wait for the next year.'}

        elif action_type == 'operations_call':
            # action_data: network_rpc.encode_operations_call(...) - any game-changing Operations call.
            # Run in a worker thread under the game's lock (the AIs may be playing); one action at a
            # time, in the order they arrived.
            import asyncio
            async with _action_order(session):
                result, state = await asyncio.to_thread(_operations_call_and_state, session, player, action_data)

        elif action_type == 'end_year':
            # The year ends once every connected, living human is ready (the server runs the AIs).
            active_player_ids = _year_enders(session)
            session['end_year_ready'].add(player_id)
            print(f"{player.get_name()} is ready to end {game.get_year()} "
                  f"({len(session['end_year_ready'] & active_player_ids)}/{len(active_player_ids)})")
            # Kept on the game too, so every client shows who is ready (and greys out End Year).
            ui.mark_human_ready_for_year_end(player)
            
            # Check if all active players are ready
            if active_player_ids.issubset(session['end_year_ready']):
                result = await _end_year_if_everyone_ready(session_id) or {
                    'success': True, 'message': 'Ready to end year', 'waiting_for_others': True}
                if not result['success']:
                    # Year advance failed - remove this player from ready
                    session['end_year_ready'].discard(player_id)
                    player._ready_for_end_year_year = None
                    result['message'] = 'Year advance failed: ' + result.get('message', 'Unknown error')
            else:
                # Not all players ready yet
                ready_count = len(session['end_year_ready'])
                total_count = len(active_player_ids)
                result = {
                    'success': True,
                    'message': f'Ready to end year ({ready_count}/{total_count} players ready)',
                    'waiting_for_others': True,
                    'ready_count': ready_count,
                    'total_count': total_count
                }
                # Broadcast update to all players about who's ready
                await sio.emit('end_year_status', {
                    'ready_count': ready_count,
                    'total_count': total_count,
                    'ready_players': [session['player_names'][pid] for pid in session['end_year_ready']]
                }, room=session_id)
        
        else:
            result = {'success': False, 'message': f'Unknown action type: {action_type}'}
        # Which client's action this answers (it holds back older broadcasts until then).
        if isinstance(result, dict) and isinstance(data.get('client_seq'), int):
            result = dict(result, client_seq=data['client_seq'], client_id=client_ids.get(sid),
                          client_run=run)
        
        # Everyone gets the new state after every action (even a failed one: the state is still
        # the latest); the acting client is also told about a failure. (What the call returned
        # goes only to the client that made it, in the answer below.)
        if state is None:
            state = await session_state(session)
        broadcast_result = {k: v for k, v in result.items() if k != 'value'} if isinstance(result, dict) else result
        await sio.emit('game_state', {
            'game_state': state,
            'action_result': broadcast_result,
        }, room=session_id)
        if not result.get('success'):
            await sio.emit('action_failed', broadcast_result, room=sid)
        # The answer to a client waiting for it (Socket.IO acknowledgement; sent after the state,
        # so the client has the state the answer belongs to).
        return result

    except Exception as e:
        print(f"Error processing action: {e}")
        import traceback
        traceback.print_exc()
        await sio.emit('error', {'message': str(e)}, room=sid)
        return {'success': False, 'message': str(e), 'error_kind': type(e).__name__}


def _year_enders(session) -> set:
    """Players whose End Year the year end waits for: the connected humans still playing, or,
    when none is left (the rest are AIs), the connected players watching."""
    players = session['game'].get_players()
    seated = set(session['players'].values())
    living = {pid for pid in seated if not players[pid].is_eliminated}
    return living or seated


async def _end_year_if_everyone_ready(session_id: str):
    """End the year when every connected, living human is ready; returns the year-end result, or
    None when someone is still playing (or nobody is connected)."""
    session = game_sessions.get(session_id)
    if session is None or session.get('advancing_year'):
        return None
    game, ui = session['game'], session['ui']
    active = _year_enders(session)
    if not active or not active.issubset(session['end_year_ready']):
        return None
    session['advancing_year'] = True
    try:
        # The AIs finish this year's turns first (they started when the year began).
        ai_task = session.get('ai_task')
        if ai_task is not None and not ai_task.done():
            await sio.emit('chat_message', {'message': 'Server: waiting for the AI companies to finish their turns...',
                                            'sender': 'Server'}, room=session_id)
            try:
                await ai_task
            except Exception as e:
                print(f"AI turns failed: {e}")
        result = await handle_advance_year(ui, game, _session_lock(session))
    finally:
        session['advancing_year'] = False
    if result['success']:
        session['end_year_ready'] = set()
        await _autosave_session(session_id)
        shown_live = session.pop('year_ai_actions', [])
        failures_live = session.pop('year_ai_failures', [])
        state = await session_state(session, result.pop('year_end_result', None))
        await sio.emit('year_advanced', {
            'new_year': game.get_year(),
            'message': result.get('message', 'Year advanced'),
            # Full game state, with the year-end summary each client shows (finances, events...)
            'game_state': state,
            # The whole year's AI moves: the ones shown as they happened, then the year end's.
            'ai_actions': shown_live + result.get('ai_actions', []),
            'ai_actions_shown_live': len(shown_live),
            'ai_failures': failures_live + result.get('ai_failures', []),
            'ai_failures_shown_live': len(failures_live),
        }, room=session_id)
        start_ai_in_year_turns(session_id)
    # Players who (re)joined during the year end get the game now.
    for waiting_sid in list(session.pop('awaiting_game', set())):
        if waiting_sid in session['players']:
            await _send_game_created(waiting_sid, session_id, rejoined=True)
    return result


def _autosave_path(session_id: str, year: int) -> str:
    import os
    return os.path.join(_savegames_dir(), f"server_autosave_{session_id[:8]}_{int(year)}.pkl")


def _write_autosave(session: dict, path: str) -> None:
    import pickle
    ui = session['ui']
    with _session_lock(session):
        game = ui.get_game_for_save() if hasattr(ui, 'get_game_for_save') else session['game']
        with open(path, 'wb') as f:
            pickle.dump({'game': game, 'current_player_index': 0}, f)


async def _autosave_session(session_id: str) -> None:
    """Save the game after every year end (savegames/server_autosave_<game>_<year>.pkl, loadable
    with /load) and note it in the server log."""
    import asyncio
    session = game_sessions.get(session_id)
    if session is None:
        return
    year = session['game'].get_year()
    path = _autosave_path(session_id, year)
    try:
        await asyncio.to_thread(_write_autosave, session, path)
        print(f"Autosaved game {session_id} ({year}) to {path}")
    except Exception as e:
        print(f"Autosave of game {session_id} ({year}) failed: {e}")


# Operations calls that address the shared build queue by index (first args).
BUILD_QUEUE_METHODS = frozenset({'cancel_build', 'assign_workers_to_build', 'reorder_build_queue'})


def handle_operations_call(ui, player, action_data):
    """Run a client's Operations call on the server's game, as that client's player."""
    from moves import MoveError
    from network_rpc import decode_operations_call, lines_in_call, players_in_call
    if getattr(player, 'is_eliminated', False):
        return {'success': False, 'eliminated': True,
                'message': 'Your company is out of the game: you can watch, but not act.'}
    try:
        method, args, kwargs = decode_operations_call(ui.get_game(), action_data)
    except MoveError as e:   # (e.g. a vehicle sold meanwhile)
        return {'success': False, 'message': str(e), 'error_kind': 'MoveError'}
    except Exception as e:
        return {'success': False, 'message': f'Rejected action: {e}'}
    # A player may only act for themselves (the first player argument is the one acting)
    # and only change their own lines when no player is named.
    acting = players_in_call(args, kwargs)
    if acting and acting[0] is not player:
        return {'success': False, 'message': f'{method}: you can only act for your own company'}
    if not acting:
        for line in lines_in_call(args, kwargs):
            if getattr(line, 'owner', player) is not player:
                return {'success': False, 'message': f'{method}: {line.name} is not your line'}
    if method in BUILD_QUEUE_METHODS:
        queue = ui.get_game().build_queue
        index = args[0] if args else None
        if not isinstance(index, int) or not (0 <= index < len(queue)) or queue[index].get('player') is not player:
            return {'success': False, 'message': f'{method}: not one of your constructions'}
        if method == 'reorder_build_queue':
            target = args[1] if len(args) > 1 else kwargs.get('new_index')
            if not isinstance(target, int) or not (0 <= target < len(queue)) or queue[target].get('player') is not player:
                return {'success': False, 'message': f'{method}: you can only reorder your own constructions'}
    from network_rpc import encode_value, seeded_random
    seed = action_data.get('seed')
    try:
        with seeded_random(seed if isinstance(seed, int) else None):
            outcome = getattr(ui, method)(*args, **kwargs)
    except (ValueError, KeyError, IndexError) as e:
        return {'success': False, 'message': str(e), 'error_kind': type(e).__name__}
    # (What the call returned goes back to the client that made it: see network_rpc.on_server.)
    value = encode_value(ui.get_game(), outcome) if outcome is not None else None
    if isinstance(outcome, dict) and outcome.get('success') is False:
        return {'success': False, 'message': outcome.get('error_message') or outcome.get('message') or f'{method} failed',
                'value': value}
    return {'success': True, 'method': method, 'value': value}


def handle_operations_query(ui, player, action_data):
    """Work out one of the game's calculations (network_rpc.QUERY_OPERATIONS: line costs,
    elevation choices, street snapping, forecasts...) on the server's game for a client; returns
    {'success', 'value'} or the failure. Nothing in the game changes."""
    from network_rpc import QUERY_OPERATIONS, decode_operations_call, encode_value
    try:
        method, args, kwargs = decode_operations_call(ui.get_game(), action_data, allowed=QUERY_OPERATIONS)
    except Exception as e:
        return {'success': False, 'message': f'Rejected calculation: {e}'}
    try:
        outcome = getattr(ui, method)(*args, **kwargs)
    except Exception as e:
        return {'success': False, 'message': str(e), 'error_kind': type(e).__name__}
    value = encode_value(ui.get_game(), outcome)
    if value is None and outcome is not None:
        return {'success': False, 'message': f'{method}: the answer could not be sent'}
    return {'success': True, 'value': value}


async def handle_advance_year(ui, game, lock=None):
    """Run the AI turns and the year end in a worker thread, so the server keeps answering
    clients (a long End Year must not time out their connections)."""
    import asyncio
    import contextlib

    def run():
        with lock or contextlib.nullcontext():
            return advance_year_now(ui, game)
    return await asyncio.to_thread(run)


def _action_order(session: dict):
    """Players' actions run one at a time in the order they arrived (asyncio.Lock is first come,
    first served)."""
    import asyncio
    order = session.get('action_order')
    if order is None:
        order = session['action_order'] = asyncio.Lock()
    return order


def _operations_query(session: dict, player, action_data) -> dict:
    """A client's calculation on the server's game, under the game's lock."""
    with _session_lock(session):
        return handle_operations_query(session['ui'], player, action_data)


@sio.event
async def operations_query(sid, data):
    """A client asks for one of the game's calculations (network_rpc.QUERY_OPERATIONS); the answer
    goes back to it alone (Socket.IO acknowledgement)."""
    import asyncio
    try:
        session = game_sessions.get((data or {}).get('session_id'))
        if session is None or sid not in session['players']:
            return {'success': False, 'message': 'Not part of this game session'}
        if session.get('advancing_year'):
            return {'success': False, 'message': 'The year is ending; please wait for the next year.'}
        player = session['game'].get_players()[session['players'][sid]]
        return await asyncio.to_thread(_operations_query, session, player, (data or {}).get('action_data') or {})
    except Exception as e:
        print(f"Error working out a calculation: {e}")
        return {'success': False, 'message': str(e)}


def _operations_call_and_state(session: dict, player, action_data) -> tuple:
    """A player's Operations call and the state just after it, under the game's lock."""
    with _session_lock(session):
        result = handle_operations_call(session['ui'], player, action_data)
        return result, _serialized_state(session)


# How often (seconds) the clients get the state while an AI is still playing its turn.
AI_LIVE_STATE_INTERVAL_SEC = 4.0


def start_ai_in_year_turns(session_id: str):
    """Start the AIs' turns for the session's current year: they play while the people do (as in
    a game on one computer), each AI's moves going to every client as they are made. The year end
    waits for them (session['ai_task'])."""
    import asyncio
    session = game_sessions.get(session_id)
    if session is None or session['ui'].is_game_over():
        return None
    if not session['ui'].get_ai_players_needing_in_year_turn():
        return None
    loop = asyncio.get_running_loop()
    task = loop.create_task(asyncio.to_thread(_play_ai_in_year_turns, session_id, loop))
    session['ai_task'] = task
    return task


def _play_ai_in_year_turns(session_id: str, loop) -> None:
    """(Worker thread) Each AI that has not played this year plays its turn; its moves take the
    game's lock one at a time (moves.submit_move), so people's moves go in between."""
    import asyncio
    import time
    from ai import run_pending_ai_in_year_turns, AI_TURN_TIME_BUDGET_SEC
    session = game_sessions.get(session_id)
    if session is None:
        return
    ui = session['ui']
    _session_lock(session)
    year = ui.get_year()
    actions_log = session.setdefault('year_ai_actions', [])
    failures_log = session.setdefault('year_ai_failures', [])

    def broadcast(actions, failures, ai_done=None):
        if loop.is_closed():
            return
        payload = {'game_state': _serialized_state(session), 'ai_actions': actions,
                   'ai_failures': failures, 'ai_year': year}
        if ai_done is not None:
            payload['ai_turn_done'] = ai_done
        if loop.is_closed():
            return  # (the server is shutting down)
        try:
            asyncio.run_coroutine_threadsafe(sio.emit('game_state', payload, room=session_id), loop).result(timeout=60)
        except Exception as e:
            print(f"Could not send the AI moves: {e}")

    for player in list(ui.get_ai_players_needing_in_year_turn()):
        if game_sessions.get(session_id) is not session or ui.get_year() != year or ui.is_game_over():
            return
        name = player.get_name()
        unsent = []
        last_sent = [time.monotonic()]

        def on_progress(ai_name, description):
            entry = (str(ai_name), str(description))
            unsent.append(entry)
            actions_log.append(entry)
            if time.monotonic() - last_sent[0] >= AI_LIVE_STATE_INTERVAL_SEC:
                broadcast(list(unsent), [])
                unsent.clear()
                last_sent[0] = time.monotonic()
        try:
            _results, failures = run_pending_ai_in_year_turns(
                ui, players=[player], deadline_sec=AI_TURN_TIME_BUDGET_SEC, progress_callback=on_progress)
        except Exception as e:
            import traceback
            traceback.print_exc()
            failures = [(name, str(e))]
            ui.mark_ai_in_year_turn_completed(player)
        failures = [(str(n), str(r)) for n, r in failures]
        failures_log.extend(failures)
        for n, r in failures:
            print(f"AI problem ({n}): {r}")
        print(f"{name} played {year}: {int(getattr(player, '_ai_in_year_action_count', 0) or 0)} action(s)")
        broadcast(list(unsent), failures, ai_done=name)


def advance_year_now(ui, game):
    """AI turns, then advance_year_complete; newly spawned AIs also get a turn.

    The result carries ``ai_actions`` [(AI name, action description), ...] and ``ai_failures``
    [(AI name, reason), ...] for the clients' AI Watch tab."""
    ai_actions = []
    ai_failures = []

    def on_progress(name, description):
        ai_actions.append((name, description))
    if ui.is_game_over():
        return {'success': False, 'message': 'The game is over.'}
    try:
        old_year = game.get_year()
        from ai import (
            run_ai_turn,
            AIIdleTurnError,
            validate_ai_turn_results,
            run_pending_ai_in_year_turns,
            AI_TURN_TIME_BUDGET_SEC,
        )
        for p in ui.get_active_players():
            if not getattr(p, 'is_ai', False):
                ui.mark_human_ready_for_year_end(p)
        pending = ui.get_ai_players_needing_in_year_turn()
        _results, failures = run_pending_ai_in_year_turns(
            ui, players=pending, deadline_sec=AI_TURN_TIME_BUDGET_SEC, progress_callback=on_progress,
        )
        ai_failures.extend((str(name), str(reason)) for name, reason in failures)
        if not ui.all_players_completed_year_actions():
            return {
                'success': False,
                'message': 'Cannot advance year until every player has finished (waiting on AI turns).',
            }
        # Use the proper advance_year_complete method which handles all year-end logic
        result = ui.advance_year_complete(old_year)
        memory_care.give_back()
        # AIs that spawn after turn 1 get to take actions in the same round
        if result and result.get('new_ai_spawned'):
            new_info = result['new_ai_spawned']
            new_player = new_info.get('player') if isinstance(new_info, dict) else None
            if new_player is not None:
                try:
                    acts = run_ai_turn(ui, new_player, progress_callback=on_progress)
                    validate_ai_turn_results(ui, new_player, acts)
                except AIIdleTurnError as e:
                    print(f"AI turn idle for newly spawned {new_player.get_name()}: {e}")
                except Exception as e:
                    print(f"AI turn failed for newly spawned {new_player.get_name()}: {e}")
                    ai_failures.append((new_player.get_name(), str(e)))
                    import traceback
                    traceback.print_exc()
                finally:
                    ui.mark_ai_in_year_turn_completed(new_player)
        for name, reason in ai_failures:
            print(f"AI problem ({name}): {reason}")
        new_year = result.get('new_year', old_year + 1)
        return {
            'success': True,
            'message': f'Year advanced to {new_year}',
            'new_year': new_year,
            'year_end_result': result,
            'ai_actions': ai_actions,
            'ai_failures': ai_failures,
        }
    except Exception as e:
        print(f"Error advancing year: {e}")
        import traceback
        traceback.print_exc()
        return {'success': False, 'message': str(e)}


@sio.event
async def list_games(sid, data):
    """List available game sessions"""
    available_games = []
    for session_id, session in game_sessions.items():
        game = session['game']
        available_games.append({
            'session_id': session_id,
            'num_players': len(session['players']),
            'max_players': len(game.get_players()),
            'year': game.get_year(),
            'is_playing': game.is_playing
        })
    
    await sio.emit('games_list', {'games': available_games}, room=sid)


SERVER_COMMANDS_HELP = (
    "Server commands (game creator only): "
    "/help - this list; "
    "/players - each company, its money and lines, and who is connected; "
    "/save - save the game; "
    "/load [save name] - load a saved game for everyone (no name: list the saves); "
    "/endyear - end the year now without waiting for everyone; "
    "/kick [player] - disconnect a player (their company stays theirs to rejoin); "
    "/changenumais [num] - add or retire AI companies until [num] are playing; "
    "/addhuman [name] - add a company for a new human player to join; "
    "/chat [player] [message] or /chat [message] - message from the server"
)


def _savegames_dir() -> str:
    import os
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'savegames')
    os.makedirs(path, exist_ok=True)
    return path


def _find_player_index(session: dict, name: str):
    """Index of the company called ``name`` (case ignored), or None."""
    names = [p.get_name() for p in session['game'].get_players()]
    wanted = (name or '').strip().lower()
    return next((i for i, n in enumerate(names) if n.lower() == wanted), None)


async def _broadcast_state(session_id: str) -> None:
    session = game_sessions[session_id]
    session['player_names'] = [p.get_name() for p in session['game'].get_players()]
    await sio.emit('game_state', {'game_state': await session_state(session)}, room=session_id)


def _players_report(session: dict) -> str:
    game, ui = session['game'], session['ui']
    connected = set(session['players'].values())
    rows = []
    for i, p in enumerate(game.get_players()):
        kind = 'AI' if getattr(p, 'is_ai', False) else 'human'
        if getattr(p, 'is_eliminated', False):
            status = 'out of the game'
        elif getattr(p, 'is_ai', False):
            status = 'playing'
        else:
            status = 'connected' if i in connected else 'not connected'
        rows.append(f"{p.get_name()} ({kind}, {status}): ${int(ui.get_player_money(p)):,}, "
                    f"{len(p.get_line_names() or [])} lines")
    return "Companies: " + "; ".join(rows)


def _active_ais(game) -> list:
    return [p for p in game.get_players()
            if getattr(p, 'is_ai', False) and not getattr(p, 'is_eliminated', False)
            and not getattr(p, 'is_public_ta', False)]


def _change_number_of_ais(session: dict, target: int) -> str:
    """Add AI companies (each joins with the average money of those playing) or retire the
    newest ones (their lines go to the marketplace) until ``target`` AIs are playing."""
    ui, game = session['ui'], session['game']
    with _session_lock(session):
        active = _active_ais(game)
        added, retired = [], []
        while len(active) < target:
            spawned = ui._try_spawn_random_ai(game.get_year())
            if not spawned:
                break
            added.append(spawned['name'])
            active = _active_ais(game)
        while len(active) > target:
            newest = active[-1]
            ui.eliminate_player(newest)
            retired.append(newest.get_name())
            active = _active_ais(game)
    parts = []
    if added:
        parts.append("added " + ", ".join(added))
    if retired:
        parts.append("retired " + ", ".join(retired) + " (their lines go to the marketplace)")
    noun = 'company' if len(active) == 1 else 'companies'
    return (f"{len(active)} AI {noun} now playing" + (": " + "; ".join(parts) if parts else "") + ".")


def _add_human_company(session: dict, name: str) -> str:
    """A new company for a human player to join, with the average money of those playing."""
    from operations import create_single_ai_player
    from player_colors import assign_player_color_index, next_available_color_index
    from game_presets import STARTING_TRAINSETS
    ui, game = session['ui'], session['game']
    with _session_lock(session):
        players = game.get_players()
        if any(p.get_name().lower() == name.lower() for p in players):
            return f"A company called {name} already exists."
        playing = [p for p in players if not getattr(p, 'is_eliminated', False)
                   and not getattr(p, 'is_public_ta', False)]
        money = max(5000, int(sum(int(ui.get_player_money(p)) for p in playing) / len(playing))) if playing else _STARTING_MONEY
        player_id = max((p.get_player_id() for p in players), default=-1) + 1
        new_player = create_single_ai_player(player_id, name, money)
        new_player.is_ai = False
        new_player.ai_focus = None
        new_player.trainsets = list(new_player.trainsets[:max(0, int(STARTING_TRAINSETS))])
        assign_player_color_index(new_player, next_available_color_index(players))
        game.add_player(new_player)
    return (f"Added {name} with ${money:,}. A player can now join the game from the lobby "
            f"to take that company.")


def _load_saved_game(name: str):
    """(Operations, save name) for a save in savegames/, or raise ValueError."""
    import os
    import pickle
    from operations import Operations
    folder = _savegames_dir()
    base = os.path.basename(name or '').removesuffix('.pkl')
    path = os.path.join(folder, base + '.pkl')
    if not base or not os.path.isfile(path):
        raise ValueError(f"No save called {name}")
    with open(path, 'rb') as f:
        save_data = pickle.load(f)
    ui = Operations([])
    ui.set_game_from_load(save_data['game'])
    from inflation_utils import set_inflation_rate_multiplier
    set_inflation_rate_multiplier(getattr(save_data['game'], 'inflation_rate', 1.0))
    return ui, base


async def _server_command(sid: str, session_id: str, session: dict, message: str) -> None:
    """Run a game creator's /command typed in the chat."""
    import asyncio

    async def reply(text, everyone=False):
        await sio.emit('chat_message', {'message': f"Server: {text}", 'sender': 'Server'},
                       room=session_id if everyone else sid)

    parts = message[1:].split(maxsplit=2)
    cmd = (parts[0] if parts else '').lower()
    rest = message[1:].split(maxsplit=1)[1].strip() if len(message[1:].split(maxsplit=1)) > 1 else ''
    game = session['game']
    player_names = session['player_names']
    if cmd == 'help':
        await reply(SERVER_COMMANDS_HELP)
    elif cmd == 'players':
        await reply(_players_report(session))
    elif cmd == 'save':
        import os
        import pickle
        import time
        save_name = f"server_save_{int(time.time())}"
        save_path = os.path.join(_savegames_dir(), f"{save_name}.pkl")
        try:
            with _session_lock(session):
                with open(save_path, 'wb') as f:
                    pickle.dump({'game': game, 'current_player_index': 0}, f)
            await reply(f"Game saved as {save_name}", everyone=True)
        except Exception as e:
            await reply(f"Save failed: {e}")
    elif cmd == 'load':
        import os
        if not rest:
            saves = sorted(f[:-4] for f in os.listdir(_savegames_dir()) if f.endswith('.pkl'))
            await reply("Saves: " + (", ".join(saves[-20:]) if saves else "none") + ". Use /load [save name].")
            return
        if session.get('advancing_year') or (session.get('ai_task') is not None and not session['ai_task'].done()):
            await reply("Wait until the AI companies and the year end have finished, then load.")
            return
        try:
            ui, base = await asyncio.to_thread(_load_saved_game, rest)
        except Exception as e:
            await reply(f"Load failed: {e}")
            return
        with _session_lock(session):
            session['ui'], session['game'] = ui, ui.get_game()
            session['lock'] = None
            session.pop('lock', None)
        count = len(ui.get_game().get_players())
        session['players'] = {s: pid for s, pid in session['players'].items() if pid < count}
        session['player_names'] = [p.get_name() for p in ui.get_game().get_players()]
        session['end_year_ready'] = set()
        await reply(f"Loaded {base} ({ui.get_game().get_year()}).", everyone=True)
        for seated_sid in list(session['players']):
            await _send_game_created(seated_sid, session_id, rejoined=True)
        start_ai_in_year_turns(session_id)
    elif cmd == 'endyear':
        if session.get('advancing_year'):
            await reply("The year is already ending.")
            return
        await reply("Ending the year now.", everyone=True)
        session['end_year_ready'] = set(_year_enders(session)) | set(session['end_year_ready'])
        if await _end_year_if_everyone_ready(session_id) is None:
            await reply("The year could not end (no connected players?).")
    elif cmd == 'kick':
        index = _find_player_index(session, rest)
        if index is None:
            await reply(f"Unknown player {rest}. Use /players.")
            return
        target_sid = next((s for s, pid in session['players'].items() if pid == index), None)
        if target_sid is None:
            await reply(f"{player_names[index]} is not connected.")
            return
        if target_sid == sid:
            await reply("You cannot kick yourself.")
            return
        await sio.emit('chat_message', {'message': 'Server: You were disconnected by the game creator.',
                                        'sender': 'Server'}, room=target_sid)
        await disconnect(target_sid)
        try:
            await sio.disconnect(target_sid)
        except Exception:
            pass
        await reply(f"{player_names[index]} was disconnected (their company stays theirs if they rejoin).",
                    everyone=True)
    elif cmd == 'changenumais':
        try:
            target = int(rest)
        except ValueError:
            await reply("Usage: /changenumais [number of AI companies]")
            return
        if target < 0 or target > 20:
            await reply("Choose between 0 and 20 AI companies.")
            return
        text = await asyncio.to_thread(_change_number_of_ais, session, target)
        await reply(text, everyone=True)
        await _broadcast_state(session_id)
    elif cmd == 'addhuman':
        if not rest:
            await reply("Usage: /addhuman [company name]")
            return
        text = await asyncio.to_thread(_add_human_company, session, rest[:40])
        await reply(text, everyone=True)
        await _broadcast_state(session_id)
    elif cmd == 'chat':
        # /chat [player] [message] or /chat [message]
        if len(parts) >= 2:
            arg = parts[1]
            if len(parts) >= 3:
                target_name, text = arg, parts[2]
                target_id = next((i for i, n in enumerate(player_names) if n.lower() == target_name.lower()), None)
                if target_id is not None:
                    target_sid = next((s for s, pid in session['players'].items() if pid == target_id), None)
                    if target_sid:
                        await sio.emit('chat_message', {'message': f"Server: {text}", 'sender': 'Server'}, room=target_sid)
                    else:
                        await reply(f"Player {target_name} not connected")
                else:
                    await reply(f"Unknown player {target_name}")
            else:
                await reply(arg, everyone=True)
        else:
            await sio.emit('error', {'message': 'Usage: /chat [player] [message] or /chat [message]'}, room=sid)
    else:
        await reply("Unknown command. Type /help for the list.")


@sio.event
async def chat(sid, data):
    """Handle chat messages. Server controller (game creator) can use /commands."""
    try:
        session_id = data.get('session_id')
        message = (data.get('message') or '').strip()
        if not message:
            return
        if session_id not in game_sessions:
            await sio.emit('error', {'message': 'Not in a game session'}, room=sid)
            return
        session = game_sessions[session_id]
        game = session['game']
        player_names = session['player_names']
        player_id = session['players'].get(sid)
        sender_name = player_names[player_id] if player_id is not None and 0 <= player_id < len(player_names) else 'Unknown'
        creator_sid = session.get('creator_sid')
        # Commands: only game creator can use
        if message.startswith('/') and sid == creator_sid:
            await _server_command(sid, session_id, session, message)
        else:
            if message.startswith('/') and sid != creator_sid:
                await sio.emit('chat_message', {'message': 'Only the game creator can use /commands', 'sender': 'Server'}, room=sid)
            else:
                await sio.emit('chat_message', {'message': message, 'sender': sender_name}, room=session_id)
    except Exception as e:
        print(f"Error in chat: {e}")
        import traceback
        traceback.print_exc()
        await sio.emit('error', {'message': str(e)}, room=sid)


@sio.event
async def update_setting(sid, data):
    """Handle setting change from client and broadcast to all"""
    global settings_customized
    setting_name = data.get('setting')
    value = data.get('value')
    
    if setting_name in game_settings:
        game_settings[setting_name] = value
        settings_customized = True
        # Broadcast to all connected clients
        await sio.emit('settings_updated', {setting_name: value}, room=None)
        print(f"Setting {setting_name} updated to {value} by {sid}")


@sio.event
async def start_game(sid, data):
    """Start a game for every connected client with the starting client's settings, or join the
    game already running."""
    try:
        data = data or {}
        player_names = data.get('player_names') or game_settings.get('player_names', ['Player1', 'Player2'])
        from map_preset_loader import get_new_game_default_preset
        operations_kwargs = data.get('operations_kwargs') or {
            'map_preset_name': get_new_game_default_preset(),
            'map_width': game_settings.get('map_width', 100),
            'map_height': game_settings.get('map_height', 75),
            'starting_money': game_settings.get('starting_money', _STARTING_MONEY),
            'worker_replenishment_rate': game_settings.get('worker_replenishment_rate', 1.0),
        }
        if 'ai_player_indices' in data:
            operations_kwargs = {**operations_kwargs, 'ai_player_indices': data.get('ai_player_indices') or []}
        await _start_or_join(sid, list(player_names), operations_kwargs)
    except Exception as e:
        import traceback
        traceback.print_exc()
        await sio.emit('error', {'message': str(e)}, room=sid)


async def index(request: web.Request):
    """Health check endpoint"""
    return web.json_response({
        'status': 'running',
        'active_sessions': len(game_sessions)
    })

app.router.add_get('/', index)


if __name__ == '__main__':
    import sys
    
    # Default port
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
    
    print(f"Starting GoCommuter server on port {port}")
    print("Server will accept connections from clients")
    print(f"Server listening on all interfaces (0.0.0.0:{port})")
    print(f"Connect from other devices using: http://<server_ip>:{port}")
    
    web.run_app(app, host='0.0.0.0', port=port)


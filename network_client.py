#!/usr/bin/env python3
"""
Client-side networking module for GoCommuter
Handles connection to game server and message passing
"""
import importlib.util
import pickle
import base64
from typing import Optional, Dict, Any
import socketio
from engineio.payload import Payload as _EngineIOPayload
# Over HTTP polling many messages travel in one request (a quick turn sends dozens of moves);
# engine.io refuses requests with more than 16 by default, which would drop those moves.
_EngineIOPayload.max_decode_packets = max(_EngineIOPayload.max_decode_packets, 2000)
import threading
try:
    import socketio.exceptions
except ImportError:
    # Fallback for older versions
    socketio.exceptions = socketio
from PyQt6.QtCore import QObject, pyqtSignal, QThread
from game import Game
from message_protocol import parse_server_address


_claimed_identity_slots = {}  # slot -> QLockFile held by this process


def _identity_dir():
    import os
    from pathlib import Path
    override = os.environ.get('GOCOMMUTER_NETWORK_ID_DIR')
    return Path(override) if override else Path.home() / '.gocommuter'


def persistent_client_id() -> str:
    """This game instance's network identity. It is stored on disk, so after a restart or a lost
    connection the server recognises the player and gives them back their company.

    A second copy of the game running on the same computer locks the first id and uses the next,
    so two windows never claim each other's company."""
    import uuid
    from PyQt6.QtCore import QLockFile
    folder = _identity_dir()
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError:
        return uuid.uuid4().hex  # nowhere to keep it: identified for this run only
    for slot in range(64):
        if slot in _claimed_identity_slots:
            continue
        lock = QLockFile(str(folder / f'network_client_{slot}.lock'))
        lock.setStaleLockTime(0)
        if not lock.tryLock(0):
            continue
        _claimed_identity_slots[slot] = lock
        id_file = folder / f'network_client_{slot}.id'
        try:
            client_id = id_file.read_text(encoding='utf-8').strip()
        except OSError:
            client_id = ''
        if not (8 <= len(client_id) <= 64):
            client_id = uuid.uuid4().hex
            try:
                id_file.write_text(client_id, encoding='utf-8')
            except OSError:
                pass
        return client_id
    return uuid.uuid4().hex


class NetworkClient(QObject):
    """Network client that integrates with PyQt6 event loop"""
    
    # Signals for UI updates
    connected = pyqtSignal(dict)  # Emitted when connected
    disconnected = pyqtSignal()  # Emitted when disconnected
    game_created = pyqtSignal(dict)  # Emitted when game is created
    game_state_received = pyqtSignal(dict)  # Emitted when game state is received
    player_joined = pyqtSignal(dict)  # Emitted when a player joins
    player_left = pyqtSignal(dict)  # Emitted when a player leaves
    action_result = pyqtSignal(dict)  # Emitted when action completes
    error_received = pyqtSignal(str)  # Emitted when error occurs
    settings_updated = pyqtSignal(dict)  # Emitted when settings are updated
    year_advanced = pyqtSignal(dict)  # Emitted when year advances
    end_year_status = pyqtSignal(dict)  # Emitted when end year status updates
    chat_received = pyqtSignal(dict)  # Emitted when chat message received {message, sender}
    lobby_players = pyqtSignal(dict)  # Who is connected to the server (before a game starts too)
    
    def __init__(self, server_url: str = "http://localhost:8080", port: Optional[int] = None):
        super().__init__()
        self.server_url = parse_server_address(server_url, port=port)
        self.sio: Optional[socketio.Client] = None
        self.session_id: Optional[str] = None
        self.player_id: Optional[int] = None
        self.player_name: Optional[str] = None
        self.connected_flag = False
        self.server_sid: Optional[str] = None  # the server's id for this connection (sio.sid is another id)
        self.client_id: Optional[str] = None  # set on first connect (persistent_client_id)
        # Game-changing actions sent but not yet answered by the server (their numbers). While
        # any are pending, state broadcasts made before them are not adopted (they would undo
        # the action on screen until the server's answer arrives).
        self.next_action_seq = 0
        self.pending_action_seqs: set = set()
        self.pending_since: float = 0.0
        # Actions sent and not yet answered, kept to send again after a reconnect (an action sent
        # just as the connection dropped is otherwise lost). The server carries out each
        # (client, run, number) once, so one that did arrive is not done twice.
        import uuid
        self.client_run = uuid.uuid4().hex
        self.unanswered_actions: dict = {}   # seq -> (action_type, action_data)
        self.last_state_version = 0   # (the newest server state received: older ones are ignored)
        self._resend_due = False   # (back in the game: the unanswered actions go before new ones)
        self._resend_lock = threading.Lock()
        # Actions whose answer a caller is waiting for (ask): seq -> the state sent with it.
        self._asked_states: dict = {}
        
    def connect_to_server(self):
        """Connect to the game server"""
        try:
            # Use websocket transport only (avoids need for requests package for polling)
            # Keep trying to reconnect after a dropped connection (the server keeps the player's seat).
            self.sio = socketio.Client(reconnection=True, reconnection_attempts=0,
                                       reconnection_delay=1, reconnection_delay_max=5)
            self._setup_event_handlers()
            if self.client_id is None:
                self.client_id = persistent_client_id()
            # Use wait_timeout to avoid hanging and specify websocket transport only
            self.sio.connect(
                self.server_url, wait_timeout=5, auth={'client_id': self.client_id},
                transports=['websocket', 'polling'] if importlib.util.find_spec('websocket') else ['polling'],
            )
            self.connected_flag = True
            print(f"Connected to server: {self.server_url}")
        except socketio.exceptions.ConnectionError as e:
            error_msg = (f"Could not connect to server at {self.server_url}.\n\n"
                        f"Make sure the server is running.\n\n"
                        f"To start the server, open a terminal and run:\n"
                        f"  python server.py\n\n"
                        f"Then try connecting again.")
            print(f"Connection error: {e}")
            self.error_received.emit(error_msg)
        except Exception as e:
            error_msg = f"Connection error: {str(e)}"
            print(f"Error connecting to server: {e}")
            import traceback
            traceback.print_exc()
            self.error_received.emit(error_msg)
    
    def disconnect_from_server(self):
        """Disconnect from the game server"""
        if self.sio:
            try:
                if self.connected_flag:
                    self.sio.disconnect()
            except Exception:
                pass
            self.sio = None
        self.connected_flag = False
        self.session_id = None
        self.player_id = None
        self.player_name = None
        self.disconnected.emit()
    
    def _setup_event_handlers(self):
        """Setup Socket.IO event handlers"""
        
        @self.sio.event
        def connect():
            # Also after an automatic reconnect: the server puts the player back in their game
            # (it sends game_created again).
            self.connected_flag = True
            self.connected.emit({'status': 'connected'})
        
        @self.sio.event
        def disconnect(*_reason):
            self.connected_flag = False
            try:
                self.disconnected.emit()
            except RuntimeError:
                pass  # the Qt object is already gone (application shutting down)
        
        @self.sio.on('connected')
        def on_connected(data):
            print(f"Server message: {data}")
            self.server_sid = (data or {}).get('sid')
            server_id = (data or {}).get('client_id')
            if isinstance(server_id, str) and server_id:
                self.client_id = server_id  # the server's id for us if it did not take ours
        
        @self.sio.on('game_created')
        def on_game_created(data):
            print(f"Received game_created event, keys: {list(data.keys()) if data else 'None'}")
            self.session_id = data.get('session_id')
            self.player_id = data.get('player_id')
            self.player_name = data.get('player_name')
            
            # Validate game_state exists
            game_state = data.get('game_state')
            if not game_state:
                print("Error: No game_state in game_created data")
                self.error_received.emit("No game state received from server")
                return
            
            if 'game_data' not in game_state:
                print(f"Error: No 'game_data' in game_state. Keys: {list(game_state.keys())}")
                self.error_received.emit("Invalid game state format from server")
                return
            
            print(f"Game state received: {len(game_state.get('game_data', ''))} chars of game_data")
            self.last_state_version = game_state.get('state_version') or 0
            self.game_created.emit(data)
            if self.unanswered_actions:
                self._resend_due = True
                # (The server sends game_created while still accepting the connection: wait for it.)
                self.sio.start_background_task(self._resend_when_connected)
        
        @self.sio.on('game_state')
        def on_game_state(data):
            answered = (data or {}).get('action_result') or {}
            seq = answered.get('client_seq') if isinstance(answered, dict) else None
            if seq in self._asked_states and answered.get('client_id') == self.client_id \
                    and answered.get('client_run') in (None, self.client_run):
                self._asked_states[seq] = (data or {}).get('game_state')   # (ask adopts it)
            if self._older_than_received((data or {}).get('game_state')):
                # Sent before a state already received (it still answers an action).
                self.note_action_answered((data or {}).get('action_result') or {})
                return
            self.game_state_received.emit(data)
        
        @self.sio.on('player_joined')
        def on_player_joined(data):
            self.player_joined.emit(data)
        
        @self.sio.on('player_left')
        def on_player_left(data):
            self.player_left.emit(data)
        
        @self.sio.on('action_failed')
        def on_action_failed(data):
            if (data or {}).get('client_seq') in self._asked_states and data.get('client_id') == self.client_id:
                return   # (the caller waiting for it reports the failure: see ask)
            self.error_received.emit(data.get('message', 'Action failed'))
        
        @self.sio.on('error')
        def on_error(data):
            self.error_received.emit(data.get('message', 'Unknown error'))
        
        @self.sio.on('games_list')
        def on_games_list(data):
            # Handle games list response
            pass
        
        @self.sio.on('settings_updated')
        def on_settings_updated(data):
            self.settings_updated.emit(data)

        @self.sio.on('lobby_players')
        def on_lobby_players(data):
            self.lobby_players.emit(data or {})
        
        @self.sio.on('year_advanced')
        def on_year_advanced(data):
            self._older_than_received((data or {}).get('game_state'))   # (never skipped)
            self.year_advanced.emit(data)
        
        @self.sio.on('end_year_status')
        def on_end_year_status(data):
            self.end_year_status.emit(data)

        @self.sio.on('chat_message')
        def on_chat_message(data):
            self.chat_received.emit(data)

    def join_game(self, session_id: str):
        """Join an existing game session"""
        if not self.connected_flag:
            self.error_received.emit("Not connected to server")
            return
        
        self.sio.emit('join_game', {
            'session_id': session_id
        })
    
    def get_game_state(self):
        """Request current game state from server"""
        if not self.connected_flag or not self.session_id:
            self.error_received.emit("Not in a game session")
            return
        
        self.sio.emit('get_game_state', {
            'session_id': self.session_id
        })
    
    def send_action(self, action_type: str, action_data: Dict[str, Any]):
        """Send a player action to the server"""
        if not self.connected_flag and self.session_id:
            self.error_received.emit(
                "The connection to the server was lost and is being restored, so this action was "
                "not sent. You will get your company back as soon as the connection returns; "
                "then try again.")
            return
        if not self.connected_flag or not self.session_id:
            self.error_received.emit("Not in a game session")
            return
        
        import time as _time
        self.next_action_seq += 1
        seq = self.next_action_seq
        if not self.pending_action_seqs:
            self.pending_since = _time.monotonic()
        self.pending_action_seqs.add(seq)
        if self._resend_due:
            self.resend_unanswered_actions()   # (older actions first, after a reconnect)
        self.unanswered_actions[seq] = (action_type, action_data)
        self._emit_action(seq, action_type, action_data)

    # How long a caller waits for the server to answer (ask) before giving up.
    ASK_TIMEOUT_SEC = 180.0

    def can_ask(self) -> bool:
        """True when calls can go to this client's server and wait for its answer (ask)."""
        return isinstance(self.sio, socketio.Client)

    def ask(self, action_type: str, action_data: Dict[str, Any], timeout_sec: float = None) -> dict:
        """Send an action ('operations_call': a move, 'operations_query': a calculation) and wait,
        in this thread, for the server's answer: {'success', 'value' (what the call returned),
        'message', 'game_state' (a move's: the state just after it)}. The caller's window stays
        as it is meanwhile (no events are handled), so nothing changes under it."""
        import time as _time
        if not self.connected_flag or not self.session_id or self.sio is None:
            return {'success': False,
                    'message': "Not connected to the server; try again when the connection is back."}
        done = threading.Event()
        box = {}

        def answered(*args):
            box['answer'] = args[0] if args else None
            done.set()

        seq = None
        try:
            if action_type == 'operations_query':
                self.sio.emit('operations_query', {'session_id': self.session_id, 'action_data': action_data},
                              callback=answered)
            else:
                self.next_action_seq += 1
                seq = self.next_action_seq
                self._asked_states[seq] = None
                if not self.pending_action_seqs:
                    self.pending_since = _time.monotonic()
                self.pending_action_seqs.add(seq)
                self.sio.emit('player_action', {
                    'session_id': self.session_id,
                    'action_type': action_type,
                    'action_data': action_data,
                    'client_seq': seq,
                    'client_run': self.client_run,
                }, callback=answered)
            deadline = _time.monotonic() + float(timeout_sec or self.ASK_TIMEOUT_SEC)
            while not done.wait(0.05):
                if not self.connected_flag:
                    return {'success': False, 'message': "The connection to the server was lost; "
                                                         "the server may or may not have done this. Check once it is back."}
                if _time.monotonic() > deadline:
                    return {'success': False, 'message': "The server did not answer in time; it may still be working."}
            answer = dict(box.get('answer') or {'success': False, 'message': 'The server gave no answer.'})
            if seq is not None:
                answer['game_state'] = self._asked_states.get(seq)
            return answer
        finally:
            if seq is not None:
                self._asked_states.pop(seq, None)

    def _emit_action(self, seq: int, action_type: str, action_data: Dict[str, Any]) -> None:
        self.sio.emit('player_action', {
            'session_id': self.session_id,
            'action_type': action_type,
            'action_data': action_data,
            'client_seq': seq,
            'client_run': self.client_run,
        })

    def _resend_when_connected(self, timeout_sec: float = 15.0) -> None:
        import time as _time
        sio = self.sio
        deadline = _time.monotonic() + timeout_sec
        while sio is self.sio and sio is not None and '/' not in getattr(sio, 'namespaces', {'/': 1}):
            if _time.monotonic() > deadline:
                return
            _time.sleep(0.05)
        if sio is self.sio:
            self.resend_unanswered_actions()

    def resend_unanswered_actions(self) -> None:
        """Back in the game after a reconnect: send the actions the server never answered again,
        in order (it skips any it already carried out)."""
        with self._resend_lock:
            if self._resend_due:
                self._resend_due = False
                self._send_unanswered_again()

    def _send_unanswered_again(self) -> None:
        if not self.unanswered_actions or not self.session_id or not self.sio:
            return
        import time as _time
        self.pending_since = _time.monotonic()
        for seq in sorted(self.unanswered_actions):
            action_type, action_data = self.unanswered_actions[seq]
            try:
                self._emit_action(seq, action_type, action_data)
            except Exception as e:
                print(f"Could not send action {seq} again: {e}")
                self._resend_due = True   # (tried again with the next action or reconnect)
                return

    def _older_than_received(self, game_state) -> bool:
        """True for a server state older than one already received; otherwise notes it as the newest."""
        version = game_state.get('state_version') if isinstance(game_state, dict) else None
        if not isinstance(version, int):
            return False
        if version < self.last_state_version:
            return True
        self.last_state_version = version
        return False

    def note_action_answered(self, action_result: dict) -> None:
        """The server answered one of this client's actions: no longer waiting for it, nor (for
        holding back broadcasts) for any earlier one."""
        if not isinstance(action_result, dict):
            return
        if action_result.get('client_id') != self.client_id:
            return
        if action_result.get('client_run') not in (None, self.client_run):
            return   # (an answer to this game's earlier run)
        seq = action_result.get('client_seq')
        if isinstance(seq, int):
            self.pending_action_seqs = {s for s in self.pending_action_seqs if s > seq}
            # (Only this one: the server answers each action, and an older resent one may still
            # be on its way.)
            self.unanswered_actions.pop(seq, None)

    def has_unanswered_actions(self, timeout_sec: float = 30.0) -> bool:
        """True while an action this client sent has not been answered (for at most
        ``timeout_sec``, after which broadcasts are adopted anyway)."""
        import time as _time
        if not self.pending_action_seqs:
            return False
        if _time.monotonic() - self.pending_since > timeout_sec:
            # The screen takes the server's state from now on; actions still unanswered stay in
            # unanswered_actions and are sent again when the connection comes back.
            self.pending_action_seqs.clear()
            return False
        return True
    
    def end_year(self):
        """Signal ready to end the year - year advances when all players are ready"""
        self.send_action('end_year', {})

    def send_chat(self, message: str):
        """Send a chat message to the server"""
        if not self.connected_flag or not self.session_id:
            return
        self.sio.emit('chat', {
            'session_id': self.session_id,
            'message': message
        })
    
    def list_games(self):
        """Request list of available games"""
        if not self.connected_flag:
            self.error_received.emit("Not connected to server")
            return
        
        self.sio.emit('list_games', {})
    
    def update_setting(self, setting: str, value):
        """Update a game setting on the server"""
        if not self.connected_flag:
            return
        
        self.sio.emit('update_setting', {
            'setting': setting,
            'value': value
        })
    
    def start_game_on_server(self, player_names: list = None, operations_kwargs: dict = None):
        """Ask the server to start a game for everyone connected.

        ``operations_kwargs`` are the Operations settings (map preset, money, AI players, ...);
        connected clients take the human (non-AI) seats in connection order.
        """
        if not self.connected_flag:
            self.error_received.emit("Not connected to server")
            return
        self.sio.emit('start_game', {
            'player_names': list(player_names or []),
            'operations_kwargs': dict(operations_kwargs or {}),
        })
    
    def deserialize_game_state(self, game_state_data: dict) -> Optional[Game]:
        """The Game from a server game_state message, or None if it is missing or unreadable."""
        game_data_b64 = (game_state_data or {}).get('game_data')
        if not isinstance(game_data_b64, str) or not game_data_b64:
            print(f"Game state without game data (keys: {list((game_state_data or {}).keys())})")
            return None
        try:
            from network_rpc import unpack_game_state
            game = unpack_game_state(base64.b64decode(game_data_b64.encode('utf-8')))
        except Exception as e:
            import traceback
            print(f"Could not read game state from server: {e}")
            traceback.print_exc()
            return None
        if not hasattr(game, 'get_players'):
            print(f"Server sent a {type(game).__name__}, not a game")
            return None
        return game


class NetworkThread(QThread):
    """Thread for running network client (since socketio needs async event loop)"""
    
    def __init__(self, client: NetworkClient):
        super().__init__()
        self.client = client
    
    def run(self):
        """Run the network client in this thread"""
        # Connect to server - socketio handles its own event loop
        self.client.connect_to_server()
        
        # Keep thread alive - socketio will handle its own event loop
        # We just need to keep the thread running
        import time
        while self.client.sio is not None:
            time.sleep(0.5)
            if not self.client.connected_flag and self.client.sio is None:
                break


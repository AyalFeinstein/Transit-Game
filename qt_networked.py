import contextlib
import os
import re
import sys
import threading
import time

import memory_care
from map_preset_loader import DEFAULT_PRESET_NAME
import pickle
import logging
from pathlib import Path
import warnings
from money_format import fmt_money

logger = logging.getLogger(__name__)

warnings.filterwarnings('ignore', category=DeprecationWarning, message='.*sipPyTypeDict.*')

from PyQt6.QtCore import Qt, QTimer, QThread, pyqtSignal, QObject
from PyQt6.QtWidgets import QApplication

QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts, True)

try:
    from PyQt6.QtWebEngineWidgets import QWebEngineView
    from PyQt6.QtWebEngineCore import QWebEngineSettings, QWebEngineProfile, QWebEnginePage
    from PyQt6.QtCore import QUrl, QDir
    WEBENGINE_AVAILABLE = True
except ImportError:
    WEBENGINE_AVAILABLE = False
    QWebEngineView = None
    QWebEngineSettings = None
    QWebEnginePage = None
    QUrl = None
    QDir = None

from PyQt6.QtWidgets import (
    QStyle,
    QMainWindow,
    QWidget,
    QPushButton,
    QVBoxLayout,
    QHBoxLayout,
    QMessageBox,
    QTabWidget,
    QLabel,
    QDialog,
    QComboBox,
    QSpinBox,
    QDoubleSpinBox,
    QInputDialog,
    QCheckBox,
    QGroupBox,
    QSlider,
    QScrollArea,
    QLineEdit,
    QFrame,
    QGridLayout,
    QListWidget,
    QListWidgetItem,
    QSizePolicy,
    QTextBrowser,
    QMenu,
    QSplitter,
    QStackedWidget,
    QToolTip,
    QPlainTextEdit,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QAbstractItemView,
)
from PyQt6.QtGui import QColor, QPainter, QPen, QBrush, QAction, QPixmap, QIcon, QGuiApplication
from PyQt6.QtCore import Qt, QRectF, QPointF, QEvent, QSize
from operations import Operations
from game_presets import STARTING_MONEY, STEADY_PACE

from qt_auxilliary import APP_LOGO_PATH, APP_SPLASH_PATH, LINE_EXTENSION_MAX_MS_PER_SEGMENT, MAP_DISPLAY_MAX_ROADS, MAP_JS_CLEAR_PENDING_ADD_STATION, MAP_JS_CLEAR_PENDING_EXTEND_LINE, MAP_JS_FINISH_LINE_CREATION, MAP_JS_READ_AND_CLEAR_PENDING_ADD_STATION, MAP_JS_READ_AND_CLEAR_PENDING_DUPLICATE_LINE, MAP_JS_READ_AND_CLEAR_PENDING_SEGMENT_SELL, MAP_JS_READ_PENDING_EXTEND_LINE, MAP_REFRESH_MAX_MS, SAVEGAMES_DIR, _MAP_ENSURE_VISIBLE_JS, _get_embedded_leaflet, _locomotive_is_self_contained, _parse_rules_markdown_sections, _write_map_html_for_osm, build_map_overview_text, build_osm_map_html, historic_streets_scripts, map_place_labels, station_place_labels, build_roads_overlay_data, compute_map_view_config, filter_population_within_bounds, grid_point_to_map_latlon, grid_route_to_map_line_points, group_marketplace_listings, marketplace_sale_html_suffix, osm_map_html_timeout_placeholder, parse_map_latlon_points_json, player_owned_line_combo_entries


def use_xwayland_on_wayland(environ=None) -> bool:
    """On a Wayland desktop, run Qt through XWayland (QT_QPA_PLATFORM=xcb) unless the player
    chose a platform. Qt 6's Wayland backend can crash when starting a game: building the first
    map view turns the window into an OpenGL one, and a resize from the desktop that arrives
    while that happens is applied to the half-rebuilt window (a segmentation fault in
    QWaylandWindow::applyConfigure). Call before the QApplication is created. True when it
    switched."""
    env = os.environ if environ is None else environ
    if not sys.platform.startswith('linux') or env.get('QT_QPA_PLATFORM'):
        return False
    on_wayland = bool(env.get('WAYLAND_DISPLAY')) or env.get('XDG_SESSION_TYPE', '').lower() == 'wayland'
    if not on_wayland or not env.get('DISPLAY'):
        return False   # no XWayland to fall back on
    env['QT_QPA_PLATFORM'] = 'xcb'
    return True


def application_window_icon():
    """Application logo as QIcon (empty if assets/locologo.png is missing)."""
    from PyQt6.QtGui import QIcon
    if APP_LOGO_PATH.is_file():
        return QIcon(str(APP_LOGO_PATH))
    return QIcon()


def apply_application_logo(widget):
    """Set window icon from application logo when the asset exists."""
    icon = application_window_icon()
    if not icon.isNull():
        widget.setWindowIcon(icon)


def _configure_tab_scroll(scroll: QScrollArea) -> None:
    """Apply shared scroll-area settings for tab bodies."""
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    scroll.setFrameShape(QScrollArea.Shape.NoFrame)
    scroll.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)


def _make_tab_body_scroll() -> tuple:
    """Create a QScrollArea with an inner QWidget/VBoxLayout for tab body content."""
    scroll = QScrollArea()
    _configure_tab_scroll(scroll)
    body = QWidget()
    body_layout = QVBoxLayout()
    body.setLayout(body_layout)
    scroll.setWidget(body)
    return scroll, body_layout


def _with_contents_bar(scroll: QScrollArea, shown: bool) -> tuple:
    """(a row with a contents bar on the left of ``scroll``, the layout its buttons go in)."""
    bar = QScrollArea()
    bar.setWidgetResizable(True)
    bar.setFixedWidth(190)
    bar.setFrameShape(QFrame.Shape.StyledPanel)
    inside = QWidget()
    page = QVBoxLayout(inside)
    page.setContentsMargins(4, 4, 4, 4)
    buttons = QVBoxLayout()
    buttons.setSpacing(1)
    page.addLayout(buttons)
    page.addStretch()
    bar.setWidget(inside)
    bar.setVisible(shown)
    row = QHBoxLayout()
    row.addWidget(bar)
    row.addWidget(scroll, 1)
    return row, buttons


def _keep_scroll_place(scroll: QScrollArea) -> None:
    """Call before making a list in ``scroll`` again: it stays scrolled to where it is. (Emptied, it would
    jump to the top; and the focus, passing from the button just clicked to another, would scroll to that.)"""
    bar = scroll.verticalScrollBar()
    kept = getattr(scroll, '_kept_place', None)       # (made again twice in a row: the first place counts)
    if kept is None:
        kept = scroll._kept_place = [bar.value()]

        def put(*_):
            if getattr(scroll, '_kept_place', None) is kept:
                bar.setValue(kept[0])

        def settled():
            try:
                put()
                bar.rangeChanged.disconnect(put)
                if getattr(scroll, '_kept_place', None) is kept:
                    scroll._kept_place = None
            except (RuntimeError, TypeError):
                pass   # (the tab was closed)
        bar.rangeChanged.connect(put)
        # (the new widgets are laid out, and the range is right again, once the event loop has run)
        QTimer.singleShot(0, lambda: QTimer.singleShot(0, settled))
    focused = QApplication.focusWidget()
    if focused is not None and scroll.isAncestorOf(focused):
        scroll.setFocus(Qt.FocusReason.OtherFocusReason)


def _scroll_to(scroll: QScrollArea, widget: QWidget) -> None:
    """Scroll so that ``widget`` is at the top."""
    scroll._kept_place = None
    top = widget.mapTo(scroll.widget(), widget.rect().topLeft()).y()
    scroll.verticalScrollBar().setValue(max(0, top - 4))


def _wrap_settings_tab_scroll(content: QWidget) -> QScrollArea:
    """Wrap a settings tab body so long forms scroll instead of clipping."""
    scroll = QScrollArea()
    _configure_tab_scroll(scroll)
    scroll.setWidget(content)
    return scroll


# OSM tile usage policy (https://operations.osmfoundation.org/policies/tiles/): a stable,
# app-identifying User-Agent (never a spoofed browser/library UA) and a valid Referer.
OSM_TILE_REFERER = "https://github.com/AyalFeinstein/Transit-Game"
APP_USER_AGENT = f"GoCommuter/1.0 (+{OSM_TILE_REFERER}) QtWebEngine"


def _configure_web_profile(profile) -> None:
    """Policy-compliant identity and a normal disk HTTP cache (tiles must be cached, not re-fetched)."""
    profile.setHttpUserAgent(APP_USER_AGENT)
    profile.setHttpAcceptLanguage("en-US,en;q=0.9")
    try:
        profile.setHttpCacheType(QWebEngineProfile.HttpCacheType.DiskHttpCache)
    except Exception:
        pass



# Keep Leaflet in sync when the QWebEngineView or map pane resizes (pan/zoom/size).
# ensureMapContainerSize must run before invalidateSize — HTML sets explicit pixel
# dimensions on #map; QWebEngineView layout resizes do not fire window.resize in JS.


class _MapPaneResizeFilter(QObject):
    """Debounced ensureMapVisible when the map web view or container changes size."""

    def __init__(self, web_view, *extra_watched):
        super().__init__(web_view)
        self._web_view = web_view
        self._watched = {web_view, *extra_watched}
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(50)
        self._timer.timeout.connect(self._invalidate)

    def eventFilter(self, watched, event):
        if watched in self._watched and event.type() == QEvent.Type.Resize:
            self._timer.start()
        return False

    def _invalidate(self):
        wv = self._web_view
        if wv is None:
            return
        try:
            if wv.parent() is None:
                return
            page = wv.page() if hasattr(wv, 'page') else None
            if page:
                page.runJavaScript(_MAP_ENSURE_VISIBLE_JS)
        except Exception:
            pass


class _MapWebViewFocusFilter(QObject):
    """Give the map web view focus when it is clicked, so Leaflet gets keyboard and wheel input.

    Never on hover: focusing a widget asks the compositor to activate its window, and on
    Wayland that crashes Qt (QWaylandWindow::shellSurface) when the pointer enters the map
    just as a dialog closes (e.g. after assigning a trainset), while the window that should
    be activated has no surface. On a click the window is only focused when the system says
    it already holds focus.
    """

    def __init__(self, web_view):
        super().__init__(web_view)
        self._web_view = web_view

    def eventFilter(self, watched, event):
        if watched is self._web_view and event.type() == QEvent.Type.MouseButtonPress:
            win = watched.window()
            handle = win.windowHandle() if win is not None else None
            if (
                watched.isVisible() and handle is not None and handle.isExposed()
                and QGuiApplication.focusWindow() == handle
                and QApplication.activeModalWidget() is None
                and QApplication.activePopupWidget() is None
                and not watched.hasFocus()
            ):
                watched.setFocus(Qt.FocusReason.MouseFocusReason)
        return False


def _install_map_web_view_resize_filter(web_view, map_container=None) -> None:
    if web_view is None:
        return
    filt = getattr(web_view, '_transit_resize_filter', None)
    if filt is None:
        filt = _MapPaneResizeFilter(web_view, map_container) if map_container else _MapPaneResizeFilter(web_view)
        web_view.installEventFilter(filt)
        web_view._transit_resize_filter = filt
    elif map_container is not None:
        filt._watched.add(map_container)
    if map_container is not None and getattr(map_container, '_transit_resize_filter', None) is None:
        map_container.installEventFilter(filt)
        map_container._transit_resize_filter = filt
    focus_filt = getattr(web_view, '_transit_focus_filter', None)
    if focus_filt is None:
        focus_filt = _MapWebViewFocusFilter(web_view)
        web_view.installEventFilter(focus_filt)
        web_view._transit_focus_filter = focus_filt


# Backward-compatible alias for tests
_MapWebViewResizeFilter = _MapPaneResizeFilter


_MAP_WEB_PROFILE = None


def map_web_profile():
    """The web profile every map view uses: tiles kept in a disk cache between sessions.

    Qt's default profile is off the record (memory cache only, the disk-cache setting is
    ignored), so every launch re-downloaded each map tile and the map filled in slowly.
    """
    global _MAP_WEB_PROFILE
    if _MAP_WEB_PROFILE is None and WEBENGINE_AVAILABLE:
        cache_dir = os.path.join(os.path.expanduser('~'), '.cache', 'gocommuter', 'webengine')
        profile = QWebEngineProfile('gocommuter-map', QApplication.instance())
        profile.setPersistentStoragePath(os.path.join(cache_dir, 'storage'))
        profile.setCachePath(os.path.join(cache_dir, 'cache'))
        profile.setHttpCacheMaximumSize(512 * 1024 * 1024)
        # No request interceptor: rewriting tile requests' headers (a Referer for these
        # local-file pages) made every OpenStreetMap tile fail. The profile's user agent
        # identifies the app, as the tile usage policy asks.
        _configure_web_profile(profile)
        _MAP_WEB_PROFILE = profile
    return _MAP_WEB_PROFILE


if WEBENGINE_AVAILABLE:
    class MapWebEnginePage(QWebEnginePage):
        """Map page whose scripts without a result callback return nothing.

        runJavaScript sends a script's last value back to Python even with no callback. For
        a Leaflet call such as ``mapInstance.setView(...)`` that value is the map object, and
        converting that huge object graph froze the page's renderer: the map stopped
        drawing tiles (grey) and answering scripts.
        """

        def runJavaScript(self, script, *args):
            if not args or not any(callable(a) for a in args):
                script = f"{script}\n;void 0;"
            return super().runJavaScript(script, *args)
else:
    MapWebEnginePage = None


def new_map_web_view(parent=None):
    """A web view for the map, on the shared caching profile."""
    web_view = QWebEngineView(parent)
    profile = map_web_profile()
    if profile is not None:
        web_view.setPage(MapWebEnginePage(profile, web_view))
    elif MapWebEnginePage is not None:
        web_view.setPage(MapWebEnginePage(web_view))
    return web_view


def _install_osm_tile_interceptor():
    """Set up the map web profile at startup (before any map view is created)."""
    if not WEBENGINE_AVAILABLE:
        return
    try:
        map_web_profile()
    except Exception as e:
        logger.warning("Could not set up the map web profile: %s", e)


def _load_map_from_file(web_view, html_content: str, player_id: int, on_load_finished=None):
    """Load map HTML from local file so OSM tiles display. setHtml blocks tile requests (grey map).

    ``on_load_finished(ok)`` replaces the callback of any earlier load. It is connected to the
    page's loadFinished: the view's own signal is not always relayed (the map then loads but
    its click handlers are never set up).
    """
    page = web_view.page()
    previous = getattr(web_view, '_transit_on_load_finished', None)
    if previous is not None:
        try:
            page.loadFinished.disconnect(previous)
        except (TypeError, RuntimeError):
            pass
    web_view._transit_on_load_finished = on_load_finished
    if on_load_finished is not None:
        page.loadFinished.connect(on_load_finished)
    path = _write_map_html_for_osm(player_id, html_content)
    if path is not None:
        import time
        url = QUrl.fromLocalFile(str(path))
        url.setQuery(f"t={int(time.time() * 1000)}")  # Cache-bust the page itself (tiles stay cached per the tile policy)
        web_view.load(url)
    else:
        # Fallback if file write fails - tiles may be grey
        web_view.setHtml(html_content, QUrl(OSM_TILE_REFERER + "/"))


# AI turns run on a background QThread in this process and hold the GIL for long stretches.
# A shorter switch interval (default 5 ms) lets the UI thread handle input and map events
# promptly while the AI computes.
sys.setswitchinterval(0.001)


_WARM_CACHES_LOCK = threading.Lock()


def _warm_caches(operations) -> None:
    """Warm the start-of-game caches on a worker thread (the window deferred them)."""
    warm = getattr(operations, 'warm_start_caches', None)
    if warm is None:
        return
    with _WARM_CACHES_LOCK:
        try:
            warm()
        except Exception as e:
            logger.debug("Cache warm-up failed: %s", e)


class FittedScrollArea(QScrollArea):
    """A section of a side column: as tall as its contents, up to ``max_height`` pixels, and
    scrolled past that. Gone while its contents are hidden or empty."""

    def __init__(self, widget: QWidget, max_height: int):
        super().__init__()
        self._max_height = int(max_height)
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        hidden = widget.isHidden() and widget.testAttribute(Qt.WidgetAttribute.WA_WState_ExplicitShowHide)
        self.setWidget(widget)
        if hidden:
            widget.hide()   # (setWidget shows it)
        self.viewport().setAutoFillBackground(False)
        widget.setAutoFillBackground(False)
        widget.installEventFilter(self)
        self.fit()

    def fit(self) -> None:
        widget = self.widget()
        if widget is None:
            return
        height = 0
        if not widget.isHidden():
            wrapped = widget.heightForWidth(max(1, self.viewport().width())) if widget.hasHeightForWidth() else -1
            height = wrapped if wrapped > 0 else widget.sizeHint().height()
        height = min(self._max_height, height)
        if self.minimumHeight() != height or self.maximumHeight() != height:
            self.setFixedHeight(height)

    def eventFilter(self, watched, event):
        if watched is self.widget() and event.type() in (
                QEvent.Type.LayoutRequest, QEvent.Type.ShowToParent, QEvent.Type.HideToParent,
                QEvent.Type.FontChange):
            QTimer.singleShot(0, self._fit_later)
        return super().eventFilter(watched, event)

    def _fit_later(self) -> None:
        try:
            self.fit()
        except RuntimeError:
            pass   # (closed meanwhile)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()


class ForecastThread(QThread):
    """Works out the Finance tab's ridership forecasts while the window stays responsive."""

    def __init__(self, operations, fresh: bool = False):
        super().__init__()
        self.operations = operations
        self.fresh = fresh   # (also while AIs take their turns)

    def run(self):
        try:
            self.operations.prepare_forecasts(self.fresh)
        except Exception:
            logger.exception("Finance forecasts failed")


class BestFareThread(QThread):
    """Works out the highest possible profit of lines for the Lines tab (Operations.line_best_fare)."""

    def __init__(self, operations, player, line_names: list, state):
        super().__init__()
        self.operations, self.player, self.line_names = operations, player, list(line_names)
        self.state = state    # (the year and network it works for)
        self.failed = set()   # (lines it could not work out)
        self.stopped = False

    def run(self):
        for name in self.line_names:
            if self.stopped:
                return
            try:
                found = self.operations.line_best_fare(self.player, name, stopped=lambda: self.stopped)
            except Exception:
                logger.exception("The best fare of %s could not be worked out", name)
                found = {}
            if not found and not self.stopped:
                self.failed.add(name)


class AIInYearTurnsThread(QThread):
    """Runs in-year AI turns in the background while humans play the same calendar year."""
    finished_turns = pyqtSignal(object, object)  # ai_results_list, ai_build_failures
    ai_progress = pyqtSignal(str, str)
    player_year_completed = pyqtSignal(str)  # player name — update End Year ready counter

    def __init__(self, operations, forecast_thread=None, best_fare_thread=None):
        super().__init__()
        self.operations = operations
        self.forecast_thread = forecast_thread   # (a ForecastThread to let finish first)
        self.best_fare_thread = best_fare_thread   # (likewise, already told to stop)

    def _progress_cb(self, player_name: str, action_name: str):
        self.ai_progress.emit(player_name, action_name)

    def _on_player_completed(self, player):
        name = player.get_name() if hasattr(player, 'get_name') else getattr(player, 'name', 'AI')
        self.player_year_completed.emit(name)

    def run(self):
        _warm_caches(self.operations)
        # The Finance tab's forecasts for the year, before the AIs start changing the lines, so the
        # tab opens at once; they are held until the AIs have finished.
        if self.forecast_thread is not None:
            self.forecast_thread.wait()
        if self.best_fare_thread is not None:
            self.best_fare_thread.wait()
        try:
            self.operations.hold_forecasts = False
            self.operations.prepare_forecasts()
        except Exception:
            logger.exception("Finance forecasts could not be prepared")
        self.operations.hold_forecasts = True
        try:
            self._take_turns()
        finally:
            self.operations.hold_forecasts = False
            memory_care.give_back()

    def _take_turns(self):
        from ai import run_pending_ai_in_year_turns, AI_TURN_TIME_BUDGET_SEC
        pending = self.operations.get_ai_players_needing_in_year_turn()
        ai_results_list, ai_build_failures = run_pending_ai_in_year_turns(
            self.operations,
            progress_callback=self._progress_cb,
            players=pending,
            deadline_sec=AI_TURN_TIME_BUDGET_SEC,
            on_player_completed=self._on_player_completed,
        )
        self.finished_turns.emit(ai_results_list, ai_build_failures)


class AdvanceYearThread(QThread):
    """Runs any remaining AI turns, then advance_year_complete (end-year sequence)."""
    finished_with_result = pyqtSignal(object, object, bool, str, object)  # result, ai_results_list, error_occurred, error_message, ai_build_failures
    ai_progress = pyqtSignal(str, str)  # player_name, action_name - for investigative mode
    player_year_completed = pyqtSignal(str)

    def __init__(self, operations, old_year):
        super().__init__()
        self.operations = operations
        self.old_year = old_year

    def _progress_cb(self, player_name: str, action_name: str):
        self.ai_progress.emit(player_name, action_name)

    def _on_player_completed(self, player):
        name = player.get_name() if hasattr(player, 'get_name') else getattr(player, 'name', 'AI')
        self.player_year_completed.emit(name)

    def run(self):
        from ai import (
            run_ai_turn,
            AIIdleTurnError,
            validate_ai_turn_results,
            run_pending_ai_in_year_turns,
            AI_TURN_TIME_BUDGET_SEC,
        )
        progress_cb = self._progress_cb
        _warm_caches(self.operations)
        pending = self.operations.get_ai_players_needing_in_year_turn()
        deadline_sec = AI_TURN_TIME_BUDGET_SEC
        ai_results_list, ai_build_failures = run_pending_ai_in_year_turns(
            self.operations,
            progress_callback=progress_cb,
            players=pending,
            deadline_sec=deadline_sec,
            on_player_completed=self._on_player_completed,
        )
        result = None
        error_occurred = False
        error_message = ""
        if not self.operations.all_players_completed_year_actions():
            error_occurred = True
            error_message = "Cannot advance year until every player has finished (AIs and humans)."
        else:
            try:
                result = self.operations.advance_year_complete(self.old_year)
            except Exception as e:
                import traceback
                traceback.print_exc()
                error_occurred = True
                error_message = str(e)
        # Run AI for newly spawned player in the same round (same as sync path)
        if result is not None and result.get('new_ai_spawned'):
            new_info = result['new_ai_spawned']
            new_player = new_info.get('player') if isinstance(new_info, dict) else None
            if new_player is not None:
                try:
                    acts = run_ai_turn(
                        self.operations, new_player,
                        progress_callback=progress_cb,
                        deadline_sec=deadline_sec,
                    )
                    validate_ai_turn_results(self.operations, new_player, acts)
                    ai_results_list.append((new_player, acts))
                except AIIdleTurnError as e:
                    ai_results_list.append((new_player, []))
                    ai_build_failures.append((new_player.get_name(), str(e)))
                except Exception as e:
                    ai_results_list.append((new_player, []))
                    ai_build_failures.append((new_player.get_name(), str(e)))
                finally:
                    # Its one turn this year, however it went (as the server and the sims do).
                    self.operations.mark_ai_in_year_turn_completed(new_player)
        if result is not None:
            result['ai_build_failures'] = ai_build_failures
        memory_care.give_back()
        self.finished_with_result.emit(result, ai_results_list, error_occurred, error_message, ai_build_failures)


from player_colors import PLAYER_COLORS, PLAYER_COLORS_HEX, NO_ALLEGIANCE_COLOR, ANTI_TRANSIT_PARTY_COLOR


def player_color_icon(color_index: int, size: int = 10) -> QIcon:
    """Small square icon in the player's assigned color."""
    pm = QPixmap(size, size)
    idx = max(0, int(color_index)) % len(PLAYER_COLORS)
    pm.fill(PLAYER_COLORS[idx])
    return QIcon(pm)


def create_player_color_swatch(color_index: int, size: int = 10) -> QLabel:
    """Small colored square for a player."""
    swatch = QLabel()
    swatch.setFixedSize(size, size)
    idx = max(0, int(color_index)) % len(PLAYER_COLORS_HEX)
    color = PLAYER_COLORS_HEX[idx]
    swatch.setStyleSheet(f"background-color: {color}; border: 1px solid #666666;")
    return swatch


class _WrappingColumns(QWidget):
    """Columns side by side that fill the width; when they do not fit, they wrap onto more
    rows (no horizontal scrolling)."""

    def __init__(self, spacing: int = 8, parent=None):
        super().__init__(parent)
        self._columns = []
        self._per_row = None
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(spacing)
        self._grid.setAlignment(Qt.AlignmentFlag.AlignTop)

    def add_column(self, widget, min_width: int) -> None:
        widget.setMinimumWidth(min_width)
        widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self._columns.append(widget)
        self._relayout(force=True)

    def _fit(self, width: int) -> int:
        spacing = self._grid.horizontalSpacing()
        per_row, used = 0, 0
        for widget in self._columns:
            need = widget.minimumWidth() + (spacing if per_row else 0)
            if per_row and used + need > width:
                break
            per_row += 1
            used += need
        return max(1, per_row)

    def _relayout(self, force: bool = False) -> None:
        per_row = self._fit(max(1, self.width()))
        if not force and per_row == self._per_row:
            return
        self._per_row = per_row
        for widget in self._columns:
            self._grid.removeWidget(widget)
        for c in range(self._grid.columnCount()):
            self._grid.setColumnStretch(c, 0)
        for i, widget in enumerate(self._columns):
            self._grid.addWidget(widget, i // per_row, i % per_row, Qt.AlignmentFlag.AlignTop)
        for c in range(per_row):
            self._grid.setColumnStretch(c, 1)

    def minimumSizeHint(self):
        hint = super().minimumSizeHint()
        widest = max((w.minimumWidth() for w in self._columns), default=0)
        return hint.__class__(widest, hint.height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._relayout()


def create_player_color_name_row(color_index: int, name: str) -> QWidget:
    """Colored square with player name (for legends and lists)."""
    row = QWidget()
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 8, 0)
    layout.setSpacing(4)
    layout.addWidget(create_player_color_swatch(color_index))
    label = QLabel(name)
    label.setWordWrap(False)
    layout.addWidget(label)
    return row


def create_status_player_money_widget():
    """Status-bar row: colored square + name/money label."""
    row = QWidget()
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(4)
    swatch = create_player_color_swatch(0)
    text = QLabel("")
    text.setWordWrap(False)
    text.setMinimumWidth(72)
    text.setMaximumWidth(200)
    text.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Preferred)
    layout.addWidget(swatch)
    layout.addWidget(text)
    row.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
    row.setFixedHeight(max(16, swatch.sizeHint().height() + 2))
    return row, swatch, text


def _elide_status_label(text: QLabel, full: str) -> None:
    text.setToolTip(full)
    available = max(text.width(), text.minimumWidth(), 72)
    available = min(available, text.maximumWidth() if text.maximumWidth() > 0 else available)
    text.setText(text.fontMetrics().elidedText(full, Qt.TextElideMode.ElideRight, available))


def set_status_player_money_display(swatch: QLabel, text: QLabel, color_index: int, name: str, money, row: QWidget = None) -> None:
    idx = max(0, int(color_index)) % len(PLAYER_COLORS_HEX)
    color = PLAYER_COLORS_HEX[idx]
    swatch.setStyleSheet(f"background-color: {color}; border: 1px solid #666666;")
    if name:
        full = f"{name}: ${fmt_money(money)}"
        text.setMinimumWidth(min(text.fontMetrics().horizontalAdvance(full) + 4, text.maximumWidth()))
        _elide_status_label(text, full)
        swatch.setVisible(True)
        if row is not None:
            row.setVisible(True)
    else:
        text.setToolTip("")
        text.setText("")
        swatch.setVisible(False)
        if row is not None:
            row.setVisible(False)


class GovernmentChamberWidget(QWidget):
    """Inverted semicircle chamber (∪-shaped): 5 rows of 10 seats each, arc opening upward, leader at bottom center.
    Seats show allegiance (player color or light grey). Click or right-click to lobby."""
    NUM_SEATS = 50
    NUM_ROWS = 5
    SEATS_PER_ROW = 10

    def __init__(self, seats_data: list, on_lobby_seat, on_lobby_leader, seats_with_allegiance: list = None, player_names: list = None, player_color_by_id: dict = None, parent=None,
                 district_info=None, on_show_district=None):
        super().__init__(parent)
        self.district_info = district_info   # seat index -> text about its district
        self.on_show_district = on_show_district
        self.seats_data = seats_data  # list of (is_favorable, is_tiebreaker) for compatibility
        self.seats_with_allegiance = seats_with_allegiance or []  # (allegiance_player_id, influence, is_tiebreaker)
        self.player_names = player_names or []
        self.player_color_by_id = player_color_by_id or {}
        self.on_lobby_seat = on_lobby_seat
        self.on_lobby_leader = on_lobby_leader
        self._seat_rects = []
        self._leader_rect = None
        self.setMinimumSize(420, 300)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)
        self.setAutoFillBackground(True)
        p = self.palette()
        p.setColor(self.backgroundRole(), QColor(22, 26, 34))
        self.setPalette(p)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.update()

    def showEvent(self, event):
        super().showEvent(event)
        self.update()

    def _compute_layout(self):
        """Compute seat positions on an inverted semicircle (∪-shaped arc opening upward). 5 rows of 10 seats, no overlap. Leader centered at bottom."""
        import math
        w, h = max(1, self.width()), max(1, self.height())
        cx = w / 2.0
        # Scaled to fill the widget: the design is 300 x 190 units (back row radius 120).
        scale = max(1.0, min((w - 40) / 280.0, (h - 30) / 190.0))
        self._seat_rects = []
        self._leader_rect = None
        seat_size = 10 * scale
        leader_size = 40 * scale
        # Arc center near the bottom; seats on arcs bulging upward (∪ shape)
        arc_center_y = h - 15 - 35 * scale
        leader_y = arc_center_y + 15 * scale
        # 5 rows, back to front, 20 units apart
        radii = [r * scale for r in (120, 100, 80, 60, 40)]
        for row in range(self.NUM_ROWS):
            r = radii[row]
            for col in range(self.SEATS_PER_ROW):
                i = row * self.SEATS_PER_ROW + col
                theta = math.pi * (col + 0.5) / self.SEATS_PER_ROW
                x = cx + r * math.cos(theta) - seat_size / 2
                y = arc_center_y - r * math.sin(theta) - seat_size / 2
                self._seat_rects.append((QRectF(x, y, seat_size, seat_size), False, i))
        self._leader_rect = (
            QRectF(cx - leader_size / 2, leader_y - leader_size / 2, leader_size, leader_size),
            True, 50
        )

    def _color_for_allegiance(self, allegiance_player_id):
        """Player color, the anti-transit party's color, or light grey for hidden seats."""
        from government import ANTI_TRANSIT_PARTY_ID, UNAFFILIATED_SEAT
        if allegiance_player_id is None or allegiance_player_id == UNAFFILIATED_SEAT:
            return NO_ALLEGIANCE_COLOR
        if allegiance_player_id == ANTI_TRANSIT_PARTY_ID:
            return ANTI_TRANSIT_PARTY_COLOR
        idx = self.player_color_by_id.get(allegiance_player_id, allegiance_player_id)
        idx = max(0, int(idx)) % len(PLAYER_COLORS)
        return PLAYER_COLORS[idx]

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.seats_data or not isinstance(self.seats_data, (list, tuple)):
            return
        self._compute_layout()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(50, 55, 65), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(1, 1, self.width() - 2, self.height() - 2, 6, 6)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        for (rect, is_leader, idx), (favorable, _) in zip(self._seat_rects, self.seats_data[:50]):
            if self.seats_with_allegiance and idx < len(self.seats_with_allegiance):
                allegiance, _, _ = self.seats_with_allegiance[idx]
                color = self._color_for_allegiance(allegiance)
            else:
                color = NO_ALLEGIANCE_COLOR if favorable is None else (QColor(34, 139, 34) if favorable else QColor(178, 34, 34))
            painter.setBrush(QBrush(color))
            painter.setPen(QPen(QColor(45, 50, 58), 1))
            painter.drawRoundedRect(rect, 5, 5)
        if len(self.seats_data) > 50:
            rect, _, _ = self._leader_rect
            if self.seats_with_allegiance and len(self.seats_with_allegiance) > 50:
                allegiance, _, _ = self.seats_with_allegiance[50]
                color = self._color_for_allegiance(allegiance)
            else:
                favorable = self.seats_data[50][0]
                color = NO_ALLEGIANCE_COLOR if favorable is None else (QColor(34, 139, 34) if favorable else QColor(178, 34, 34))
            painter.setBrush(QBrush(color))
            painter.setPen(QPen(QColor(55, 60, 70), 2))
            painter.drawRoundedRect(rect, 6, 6)
            painter.setPen(QPen(QColor(220, 220, 220)))
            f = painter.font()
            f.setPointSize(11)
            painter.setFont(f)
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "L")

    def _seat_at(self, pos):
        self._compute_layout()
        p = QPointF(pos.x(), pos.y())
        for rect, is_leader, idx in self._seat_rects:
            if rect.contains(p):
                return idx, is_leader
        if self._leader_rect:
            rect, is_leader, idx = self._leader_rect
            if rect.contains(p):
                return idx, is_leader
        return None

    def event(self, event):
        if event.type() == QEvent.Type.ToolTip and self.district_info is not None:
            hit = self._seat_at(event.pos())
            QToolTip.showText(event.globalPos(), (
                "" if hit is None else "The leader (no district)" if hit[1] else self.district_info(hit[0])), self)
            return True
        return super().event(event)

    def contextMenuEvent(self, event):
        hit = self._seat_at(event.pos())
        if hit is None:
            return
        seat_idx, is_leader = hit
        menu = QMenu(self)
        # Show allegiance and influence (disabled info line)
        allegiance_str = "No allegiance"
        influence_str = ""
        if self.seats_with_allegiance and seat_idx < len(self.seats_with_allegiance):
            allegiance, influence, _ = self.seats_with_allegiance[seat_idx]
            influence_str = f"  Influence: {influence:.2f}"
            from government import ANTI_TRANSIT_PARTY_ID, UNAFFILIATED_SEAT
            if allegiance == UNAFFILIATED_SEAT:
                allegiance_str = "Unaffiliated (until the next election)"
            elif allegiance == ANTI_TRANSIT_PARTY_ID:
                from game_presets import ANTI_TRANSIT_PARTY_NAME
                allegiance_str = ANTI_TRANSIT_PARTY_NAME
            elif allegiance is None:
                allegiance_str = "Hidden (lobbied)"
            elif allegiance < len(self.player_names):
                allegiance_str = self.player_names[allegiance]
            else:
                allegiance_str = f"Player {allegiance}"
        info_action = menu.addAction(f"Allegiance: {allegiance_str}{influence_str}")
        info_action.setEnabled(False)
        if not is_leader and self.district_info is not None:
            for line in self.district_info(seat_idx).split('\n'):
                menu.addAction(line).setEnabled(False)
            if self.on_show_district is not None:
                menu.addAction("Show the district on the map").triggered.connect(
                    lambda: self.on_show_district(seat_idx))
        menu.addSeparator()
        action = menu.addAction("Lobby this seat" if not is_leader else "Lobby leader")
        action.triggered.connect(lambda: self._do_lobby(seat_idx, is_leader))
        menu.exec(event.globalPos())

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            hit = self._seat_at(event.pos())
            if hit is not None:
                seat_idx, is_leader = hit
                self._do_lobby(seat_idx, is_leader)
                return
        super().mousePressEvent(event)

    def _do_lobby(self, seat_idx, is_leader):
        if is_leader:
            self.on_lobby_leader()
        else:
            self.on_lobby_seat(seat_idx)


# Pop-ups whose only answer is OK (information, warnings, errors) are shown as a line in the
# game's Messages list instead, once a game window is open. A box with other buttons (Yes/No...)
# still pops up.
_POPUP_ORIGINALS = {
    'information': QMessageBox.information,
    'warning': QMessageBox.warning,
    'critical': QMessageBox.critical,
}


def _game_window_for_messages():
    """The open game window that shows messages, or None (e.g. before a game starts)."""
    for widget in QApplication.topLevelWidgets():
        if isinstance(widget, MainWindow) and getattr(widget, 'operations', None) is not None \
                and getattr(widget, 'status_messages_list', None) is not None:
            return widget
    return None


def _ok_only_popup_as_message(kind: str):
    original = _POPUP_ORIGINALS[kind]

    def show(parent, title, text, *args, **kwargs):
        buttons = args[0] if args else kwargs.get('buttons')
        ok_only = buttons is None or buttons == QMessageBox.StandardButton.Ok
        window = _game_window_for_messages() if ok_only else None
        if window is None:
            return original(parent, title, text, *args, **kwargs)
        flat = " ".join(str(text or '').replace('\u26a0\ufe0f', '').split())
        label = (str(title or '').strip() + ": ") if title and not flat.lower().startswith(str(title).lower()) else ""
        level = {'critical': 'urgent', 'warning': 'important'}.get(kind)
        window.add_message(label + flat, popup=True, level=level)
        if kind != 'information':
            # A warning raised inside an open dialog (an Assign or Build dialog refusing what was
            # asked) still pops up: the dialog stays open, and the Messages list behind it is not
            # where the player is looking, so otherwise its button seems to do nothing.
            try:
                modal = QApplication.activeModalWidget()
            except Exception:
                modal = None
            if modal is not None:
                return original(parent if parent is not None else modal, title, text, *args, **kwargs)
        return QMessageBox.StandardButton.Ok
    show._ok_only_wrapper = True
    return show


def install_ok_only_popups_as_messages():
    """Route OK-only QMessageBox pop-ups to the Messages list (idempotent)."""
    for kind in _POPUP_ORIGINALS:
        current = getattr(QMessageBox, kind)
        if not getattr(current, '_ok_only_wrapper', False):
            setattr(QMessageBox, kind, staticmethod(_ok_only_popup_as_message(kind)))


# The lists in Assets (Lines, Workers, Rolling Stock) are not made again while the player is clicking,
# only once there has been no click for this long.
ASSETS_REFRESH_QUIET_SECONDS = 5.0


class _ClickWatcher(QObject):
    """Notes when the mouse was last pressed or released anywhere in the program."""

    CLICKS = (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease, QEvent.Type.MouseButtonDblClick)

    def __init__(self, app):
        super().__init__(app)
        self.last_click = float('-inf')
        app.installEventFilter(self)

    def eventFilter(self, _watched, event):
        if event.type() in self.CLICKS:
            self.last_click = time.monotonic()
        return False

    def seconds_to_wait(self) -> float:
        """How long until there was no click for ASSETS_REFRESH_QUIET_SECONDS (0: now)."""
        if QGuiApplication.mouseButtons() != Qt.MouseButton.NoButton or QApplication.activePopupWidget() is not None:
            return ASSETS_REFRESH_QUIET_SECONDS
        return max(0.0, self.last_click + ASSETS_REFRESH_QUIET_SECONDS - time.monotonic())


def _click_watcher():
    """The program's _ClickWatcher (None without an application)."""
    app = QApplication.instance()
    if app is None:
        return None
    watcher = getattr(app, '_transit_click_watcher', None)
    if watcher is None:
        watcher = app._transit_click_watcher = _ClickWatcher(app)
    return watcher


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("GoCommuter")
        apply_application_logo(self)
        self.setGeometry(100, 100, 800, 600)
        # Constrain window to never extend beyond screen
        self._screen_geom = None
        try:
            from PyQt6.QtGui import QGuiApplication
            screen = QGuiApplication.primaryScreen()
            if screen:
                self._screen_geom = screen.availableGeometry()
                self.setMaximumSize(self._screen_geom.width(), self._screen_geom.height())
                x, y = 100, 100
                w, h = min(800, self._screen_geom.width()), min(600, self._screen_geom.height())
                x = max(self._screen_geom.x(), min(x, self._screen_geom.x() + self._screen_geom.width() - w))
                y = max(self._screen_geom.y(), min(y, self._screen_geom.y() + self._screen_geom.height() - h))
                self.setGeometry(int(x), int(y), w, h)
        except Exception:
            pass
        central_widget = QWidget()
        central_layout = QVBoxLayout()
        central_widget.setLayout(central_layout)
        self.setCentralWidget(central_widget)
        _click_watcher()   # (from the start: see _when_not_clicking)
        self.tabs = QTabWidget()
        self._light_theme = False
        # Initialize station creation state
        self._station_creation_state = {}
        central_layout.addWidget(self.tabs)
        if self.statusBar():
            self.statusBar().setVisible(False)
        self.status_bar = None
        self.status_bar_layout = None
        self.status_year_label = None
        self.status_money_labels = {}
        self.status_end_year_btn = None
        self.status_end_year_timer_label = None
        self.game_tab = QWidget()
        self.game_layout = QVBoxLayout()
        self.game_tab.setLayout(self.game_layout)
        self.tabs.addTab(self.game_tab, "Game")
        self.info_tab = None
        self.info_layout = None
        self.marketplace_tab = None
        self.marketplace_layout = None
        self.current_player_index = 0
        self.layout = self.game_layout
        self.player_tabs_dict = {}
        self._player_tabs_keepalive = []
        self.operations = None
        self.is_network_mode = False
        self.assigned_player_id = 0
        self.network_client = None
        self.network_thread = None
        self.network_session_id = None
        self._local_server_process = None
        self._game_messages = []
        self._message_widgets = []
        self._setup_menu_bar()
        self.SetupGameTab()

    def closeEvent(self, event):
        forecasts = getattr(self, '_forecast_thread', None)
        if forecasts is not None and forecasts.isRunning():
            forecasts.wait(10000)   # (a second or so of work)
        best_fares = self._stop_best_fares()
        if best_fares is not None and best_fares.isRunning():
            best_fares.wait(15000)   # (it stops before the next fare)
        # The window's close button (a close from the window system, not from code) asks first;
        # "Yes" stops the client outright, background threads and all.
        if event.spontaneous():
            if not self._confirm_stop():
                event.ignore()
                return
            self._stop_client()
            return
        self._cleanup_network()
        super().closeEvent(event)

    def _confirm_stop(self) -> bool:
        """Ask before stopping: True when the player answers Yes."""
        reply = QMessageBox.question(
            self, "Stop", "Are you sure you want to stop?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return reply == QMessageBox.StandardButton.Yes

    def _stop_client(self) -> None:
        """Disconnect from any server and end this client's process immediately."""
        try:
            self._cleanup_network()
        except Exception:
            logger.debug("network cleanup before stopping failed", exc_info=True)
        import os
        os._exit(0)

    def _refresh_screen_geometry(self):
        """Track available screen area and cap maximum window size."""
        try:
            from PyQt6.QtGui import QGuiApplication
            screen = QGuiApplication.primaryScreen()
            if screen:
                self._screen_geom = screen.availableGeometry()
                self.setMaximumSize(self._screen_geom.width(), self._screen_geom.height())
        except Exception:
            pass

    def _clamp_window_to_screen(self):
        """Keep the window fully inside the available screen area."""
        self._refresh_screen_geometry()
        geom = getattr(self, '_screen_geom', None)
        if not geom:
            return
        if not self.isVisible():
            r = self.geometry()
            new_w = min(r.width(), geom.width())
            new_h = min(r.height(), geom.height())
            new_x = max(geom.x(), min(r.x(), geom.x() + geom.width() - new_w))
            new_y = max(geom.y(), min(r.y(), geom.y() + geom.height() - new_h))
            if (new_w, new_h, new_x, new_y) != (r.width(), r.height(), r.x(), r.y()):
                self.setGeometry(int(new_x), int(new_y), int(new_w), int(new_h))
            return
        fg = self.frameGeometry()
        dx = dy = 0
        shrink_w = shrink_h = 0
        if fg.left() < geom.left():
            dx = geom.left() - fg.left()
        elif fg.right() > geom.right():
            dx = geom.right() - fg.right()
        if fg.top() < geom.top():
            dy = geom.top() - fg.top()
        elif fg.bottom() > geom.bottom():
            dy = geom.bottom() - fg.bottom()
        if fg.width() > geom.width():
            shrink_w = max(shrink_w, fg.width() - geom.width())
        if fg.height() > geom.height():
            shrink_h = max(shrink_h, fg.height() - geom.height())
        if shrink_w or shrink_h:
            self.resize(max(200, self.width() - shrink_w), max(200, self.height() - shrink_h))
            fg = self.frameGeometry()
            if fg.width() > geom.width():
                self.resize(max(200, self.width() - (fg.width() - geom.width())), self.height())
        if dx or dy:
            self.move(self.x() + dx, self.y() + dy)
        fg = self.frameGeometry()
        if fg.right() > geom.right():
            self.move(self.x() - (fg.right() - geom.right()), self.y())
        if fg.bottom() > geom.bottom():
            self.move(self.x(), self.y() - (fg.bottom() - geom.bottom()))

    def showEvent(self, event):
        super().showEvent(event)
        self._clamp_window_to_screen()
        from PyQt6.QtCore import QTimer
        QTimer.singleShot(0, self._clamp_window_to_screen)

    STATUS_COLUMN_WIDTH = 240

    def _attach_game_status_bar(self, central_layout):
        """Build the status column once (year, players' money, End Year and game buttons,
        messages and chat). It sits on the left of the player's tab; see
        _dock_status_bar_in_current_tab."""
        if self.status_bar is not None:
            return
        self.status_bar = QWidget()
        self.status_bar.setFixedWidth(self.STATUS_COLUMN_WIDTH)
        self.status_bar.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        self.status_bar_layout = QVBoxLayout()
        self.status_bar_layout.setContentsMargins(4, 4, 4, 4)
        self.status_bar_layout.setSpacing(6)
        self.status_bar.setLayout(self.status_bar_layout)
        self.status_year_label = QLabel("Year: 1830")
        self.status_year_label.setWordWrap(True)
        self.status_year_label.setStyleSheet("font-weight: bold; font-size: 14px;")
        self.status_end_year_btn = QPushButton("End Year")
        self.status_end_year_btn.clicked.connect(self.advance_year_button_clicked)
        self.status_bar_layout.addWidget(self.status_year_label)

        players_widget = QWidget()
        players_widget.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        players_layout = QVBoxLayout(players_widget)
        players_layout.setContentsMargins(0, 0, 0, 0)
        players_layout.setSpacing(2)
        self.status_money_labels = {}
        for i in range(8):
            row, swatch, text = create_status_player_money_widget()
            self.status_money_labels[i] = {'widget': row, 'swatch': swatch, 'text': text}
            players_layout.addWidget(row)
        self.status_players_widget = players_widget
        self.status_bar_layout.addWidget(FittedScrollArea(players_widget, 190))

        self.status_end_year_timer_label = QLabel("")
        self.status_end_year_timer_label.setWordWrap(True)
        self.status_end_year_timer_label.setVisible(False)
        self.status_bar_layout.addWidget(FittedScrollArea(self.status_end_year_timer_label, 100))
        self.status_bar_layout.addWidget(self.status_end_year_btn)
        game_buttons = QHBoxLayout()
        game_buttons.setContentsMargins(0, 0, 0, 0)
        game_buttons.setSpacing(4)
        self.status_save_game_btn = QPushButton("Save Game")
        self.status_save_game_btn.clicked.connect(self.on_save_game_clicked)
        game_buttons.addWidget(self.status_save_game_btn)
        self.status_end_game_btn = QPushButton("End Game")
        self.status_end_game_btn.clicked.connect(self.on_end_game_clicked)
        game_buttons.addWidget(self.status_end_game_btn)
        self.status_bar_layout.addLayout(game_buttons)

        messages_label = QLabel("Messages")
        messages_label.setStyleSheet("font-weight: bold;")
        self.status_bar_layout.addWidget(messages_label)
        self.status_messages_list = QListWidget()
        self.status_messages_list.setWordWrap(True)
        self.status_messages_list.setMinimumHeight(80)
        self._message_widgets.append(self.status_messages_list)
        self.status_bar_layout.addWidget(self.status_messages_list, 1)
        self.status_messages_list.setToolTip("Double-click a message to go to where it happened")
        self._refresh_messages_display()
        install_ok_only_popups_as_messages()
        chat_row = QHBoxLayout()
        chat_row.setContentsMargins(0, 0, 0, 0)
        chat_row.setSpacing(4)
        self.status_chat_input = QLineEdit()
        self.status_chat_input.setPlaceholderText("Chat...")
        self.status_chat_input.setFixedHeight(22)
        chat_send_btn = QPushButton("Send")
        chat_send_btn.setFixedHeight(22)
        def _on_chat_send():
            text = self.status_chat_input.text().strip()
            if not text:
                return
            if getattr(self, 'is_network_mode', False) and getattr(self, 'network_client', None) and self.network_client.connected_flag:
                self.network_client.send_chat(text)
                self.status_chat_input.clear()
            elif self.operations:
                cp = self.operations.get_current_player(self.current_player_index)
                name = self.operations.get_player_name(cp) if cp else "Player"
                self.add_message(f"{name}: {text}")
                self.status_chat_input.clear()
        chat_send_btn.clicked.connect(_on_chat_send)
        self.status_chat_input.returnPressed.connect(_on_chat_send)
        chat_row.addWidget(self.status_chat_input, 1)
        chat_row.addWidget(chat_send_btn)
        self.status_bar_layout.addLayout(chat_row)
        # Parked (hidden) in the window until a player's tab takes it.
        self.status_bar.setVisible(False)
        central_layout.addWidget(self.status_bar)

    def _dock_status_bar_in_current_tab(self, *_args):
        """Move the status column into the shown player tab's left side. On tabs without
        one (Other Players, News Log, Rules…) it stays in the last player tab."""
        status_bar = getattr(self, 'status_bar', None)
        if status_bar is None or not getattr(self, 'tabs', None):
            return
        current = self.tabs.currentWidget()
        for d in (getattr(self, 'player_tabs_dict', None) or {}).values():
            if not isinstance(d, dict) or d.get('player_root') is not current:
                continue
            holder = d.get('status_holder_layout')
            if holder is None:
                return
            if status_bar.parentWidget() is not d.get('status_holder'):
                holder.addWidget(status_bar)
            status_bar.setVisible(True)
            return
        if status_bar.parentWidget() is self.centralWidget():
            status_bar.setVisible(False)

    def _on_main_tab_shown_for_layout(self, _index=None):
        """A player's own tab came to the front: give it the status column and get its
        always-visible map ready."""
        self._dock_status_bar_in_current_tab()
        if not getattr(self, 'tabs', None):
            return
        current = self.tabs.currentWidget()
        self._grow_window_for_game_layout()
        for player_id, d in (getattr(self, 'player_tabs_dict', None) or {}).items():
            if isinstance(d, dict) and current is not None and d.get('player_root') is current:
                from PyQt6.QtCore import QTimer
                QTimer.singleShot(50, lambda pid=player_id: self._ensure_map_web_view_ready(pid))
                return

    def _grow_window_for_game_layout(self):
        """The status column, map and sub-tabs need more room than the setup screen: grow a
        small window (within the screen) the first time a game is shown."""
        if self.isMaximized() or self.isFullScreen():
            return
        want_w, want_h = 1280, 820
        geom = getattr(self, '_screen_geom', None)
        if geom is not None:
            want_w = min(want_w, geom.width())
            want_h = min(want_h, geom.height())
        if self.width() >= want_w and self.height() >= want_h:
            return
        self.resize(max(self.width(), want_w), max(self.height(), want_h))
        from PyQt6.QtCore import QTimer
        QTimer.singleShot(0, self._clamp_window_to_screen)

    def _park_status_bar(self):
        """Take the status column back out of the player tabs before they are removed."""
        status_bar = getattr(self, 'status_bar', None)
        if status_bar is None:
            return
        try:
            status_bar.setVisible(False)
            self.centralWidget().layout().addWidget(status_bar)
        except RuntimeError:
            self.status_bar = None
            self.status_bar_layout = None

    def _compact_status_bar_height(self):
        """Re-lay out the status column after player rows are shown or hidden. (It fills
        the height of the player's tab, so it is not shrunk to its contents.)"""
        if not getattr(self, 'status_bar', None):
            return
        players_widget = getattr(self, 'status_players_widget', None)
        if players_widget is not None:
            players_widget.updateGeometry()
        self.status_bar.updateGeometry()
    
    def _setup_menu_bar(self):
        """Create the menu bar with File menu and New Game action"""
        menu_bar = self.menuBar()
        file_menu = menu_bar.addMenu("File")
        new_game_action = QAction("New Game", self)
        new_game_action.setShortcut("Ctrl+N")
        new_game_action.triggered.connect(self.on_new_game_clicked)
        file_menu.addAction(new_game_action)
        file_menu.addSeparator()
        load_game_action = QAction("Load Game", self)
        load_game_action.setShortcut("Ctrl+O")
        load_game_action.triggered.connect(self.on_load_game_clicked)
        file_menu.addAction(load_game_action)
        
        # Add Save Game action (enabled when game is running)
        self.save_game_action = QAction("Save Game", self)
        self.save_game_action.setShortcut("Ctrl+S")
        self.save_game_action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        self.save_game_action.triggered.connect(self.on_save_game_clicked)
        self.save_game_action.setEnabled(False)  # Enabled when game starts
        file_menu.addAction(self.save_game_action)
        self.addAction(self.save_game_action)
        file_menu.addSeparator()
        self.exit_to_menu_action = QAction("Exit to Main Menu", self)
        self.exit_to_menu_action.triggered.connect(self._exit_to_main_menu)
        file_menu.addAction(self.exit_to_menu_action)
        file_menu.addSeparator()
        game_menu = menu_bar.addMenu("Game")
        self.advance_year_action = QAction("Advance Year", self)
        self.advance_year_action.setShortcut("Ctrl+Y")
        self.advance_year_action.triggered.connect(self._menu_advance_year)
        self.advance_year_action.setEnabled(False)
        game_menu.addAction(self.advance_year_action)
        self.refresh_displays_action = QAction("Refresh Displays", self)
        self.refresh_displays_action.triggered.connect(self._menu_refresh_displays)
        self.refresh_displays_action.setEnabled(False)
        game_menu.addAction(self.refresh_displays_action)
        self.propose_merge_action = QAction("Propose Merge", self)
        self.propose_merge_action.triggered.connect(lambda: self._on_propose_merge_clicked(None))
        self.propose_merge_action.setEnabled(False)
        game_menu.addAction(self.propose_merge_action)
        game_menu.addSeparator()
        self.game_settings_action = QAction("Game Settings...", self)
        self.game_settings_action.triggered.connect(self._show_in_game_settings_dialog)
        self.game_settings_action.setEnabled(False)
        game_menu.addAction(self.game_settings_action)
        game_menu.addSeparator()
        self.game_open_news_log_action = QAction("Open News Log", self)
        self.game_open_news_log_action.setShortcut("Ctrl+Shift+N")
        self.game_open_news_log_action.setEnabled(False)
        self.game_open_news_log_action.triggered.connect(self._on_game_open_news_log)
        game_menu.addAction(self.game_open_news_log_action)
        self.game_open_ai_watch_action = QAction("Open AI Watch", self)
        self.game_open_ai_watch_action.setShortcut("Ctrl+Shift+W")
        self.game_open_ai_watch_action.setEnabled(False)
        self.game_open_ai_watch_action.triggered.connect(self._on_game_open_ai_watch)
        game_menu.addAction(self.game_open_ai_watch_action)

        # View menu - map display and tab visibility
        view_menu = menu_bar.addMenu("View")
        self.view_show_population_action = QAction("Show Population on Map", self)
        self.view_show_population_action.setCheckable(True)
        self.view_show_population_action.setChecked(True)
        self.view_show_population_action.triggered.connect(self._on_view_changed)
        view_menu.addAction(self.view_show_population_action)
        self.view_show_lines_action = QAction("Show Lines on Map", self)
        self.view_show_lines_action.setCheckable(True)
        self.view_show_lines_action.setChecked(True)
        self.view_show_lines_action.triggered.connect(self._on_view_changed)
        view_menu.addAction(self.view_show_lines_action)
        view_menu.addSeparator()
        self.view_show_game_tab_action = QAction("Show Game Tab", self)
        self.view_show_game_tab_action.triggered.connect(lambda _=False: self._open_main_tab_by_title("Game"))
        view_menu.addAction(self.view_show_game_tab_action)
        self.view_show_player_tab_action = QAction("Show Player Tab", self)
        self.view_show_player_tab_action.triggered.connect(self._open_current_player_tab)
        view_menu.addAction(self.view_show_player_tab_action)
        self.view_show_rules_tab_action = QAction("Show Rules Tab", self)
        self.view_show_rules_tab_action.triggered.connect(lambda _=False: self._open_main_tab_by_title("Rules"))
        view_menu.addAction(self.view_show_rules_tab_action)
        self.view_show_vehicles_tab_action = QAction("Show Vehicles Tab", self)
        self.view_show_vehicles_tab_action.triggered.connect(lambda _=False: self._open_main_tab_by_title("Vehicles"))
        view_menu.addAction(self.view_show_vehicles_tab_action)
        self.view_show_ai_watch_tab_action = QAction("Show AI Watch Tab", self)
        self.view_show_ai_watch_tab_action.triggered.connect(lambda _=False: self._open_main_tab_by_title("AI Watch"))
        view_menu.addAction(self.view_show_ai_watch_tab_action)
        self.view_show_news_log_tab_action = QAction("Show News Log Tab", self)
        self.view_show_news_log_tab_action.triggered.connect(lambda _=False: self._open_main_tab_by_title("News Log"))
        view_menu.addAction(self.view_show_news_log_tab_action)
        view_menu.addSeparator()
        self.view_show_other_players_tab_action = QAction("Show Other Players Tab", self)
        self.view_show_other_players_tab_action.triggered.connect(lambda _=False: self._open_main_tab_by_title("Other Players"))
        view_menu.addAction(self.view_show_other_players_tab_action)
        view_menu.addSeparator()
        self.view_light_theme_action = QAction("Light theme", self)
        self.view_light_theme_action.setCheckable(True)
        self.view_light_theme_action.setChecked(False)
        self.view_light_theme_action.triggered.connect(self._apply_theme)
        view_menu.addAction(self.view_light_theme_action)
        # Finance and Government only in Corporation menu (below)
        self.view_show_finance_tab_action = QAction("Show Finance Tab", self)
        self.view_show_finance_tab_action.triggered.connect(lambda _=False: self._open_active_player_subtab("Finance"))
        self.view_show_government_tab_action = QAction("Show Government Tab", self)
        self.view_show_government_tab_action.triggered.connect(lambda _=False: self._open_active_player_subtab("Government"))
        # Corporation menu: go to the active player's subtabs
        def _make_corp_action(label: str, subtab_name: str):
            a = QAction(label, self)
            a.triggered.connect(lambda _=False, s=subtab_name: self._open_active_player_subtab(s))
            return a
        self.view_show_assets_tab_action = _make_corp_action("Show Assets Tab", "Assets")
        self.view_show_law_tab_action = _make_corp_action("Show Law Tab", "Law")
        self.view_show_marketplace_tab_action = QAction("Open Marketplace", self)
        self.view_show_marketplace_tab_action.triggered.connect(lambda _=False: self._open_marketplace_popup(None, 'all'))
        self.view_show_map_tab_action = _make_corp_action("Show Map Tab", "Map")
        self.view_show_construction_tab_action = _make_corp_action("Show Construction Tab", "Construction")
        corporation_menu = menu_bar.addMenu("Corporation")
        corporation_menu.addAction(self.view_show_assets_tab_action)
        corporation_menu.addAction(self.view_show_law_tab_action)
        corporation_menu.addAction(self.view_show_finance_tab_action)
        corporation_menu.addAction(self.view_show_marketplace_tab_action)
        corporation_menu.addAction(self.view_show_construction_tab_action)
        corporation_menu.addAction(self.view_show_government_tab_action)
        # Help menu: open Rules and Vehicles tabs
        help_menu = menu_bar.addMenu("Help")
        help_open_rules_action = QAction("Open Rules Tab", self)
        help_open_rules_action.triggered.connect(self._help_open_rules_tab)
        help_menu.addAction(help_open_rules_action)
        help_open_vehicles_action = QAction("Open Vehicles Tab", self)
        help_open_vehicles_action.triggered.connect(self._help_open_vehicles_tab)
        help_menu.addAction(help_open_vehicles_action)
    
    def _apply_theme(self):
        """Apply light or dark theme."""
        use_light = getattr(self, 'view_light_theme_action', None) and self.view_light_theme_action.isChecked()
        self._light_theme = bool(use_light)
        app = QApplication.instance()
        if app is None:
            return
        if use_light:
            light_css = (
                "QMainWindow, QWidget, QDialog { background-color: #f5f5f5; color: #1a1a1a; } "
                "QTabWidget::pane { background-color: #ffffff; border: 1px solid #d0d0d0; } "
                "QTabBar::tab { background-color: #e0e0e0; color: #1a1a1a; padding: 6px 12px; } "
                "QTabBar::tab:selected { background-color: #ffffff; } "
                "QGroupBox { background-color: transparent; color: #1a1a1a; } "
                "QLabel { color: #1a1a1a; } "
                "QPushButton { background-color: #e0e0e0; color: #1a1a1a; border: 1px solid #b0b0b0; } "
                "QPushButton:hover { background-color: #d0d0d0; } "
                "QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox { background-color: #ffffff; color: #1a1a1a; border: 1px solid #b0b0b0; } "
                "QTextEdit, QTextBrowser, QPlainTextEdit { background-color: #ffffff; color: #1a1a1a; } "
                "QScrollArea { background-color: #f5f5f5; } "
                "QMenuBar { background-color: #e8e8e8; color: #1a1a1a; } "
                "QMenuBar::item:selected { background-color: #c0c0c0; } "
                "QMenu { background-color: #ffffff; color: #1a1a1a; } "
                "QMenu::item:selected { background-color: #c0c0c0; } "
                "QCheckBox { color: #1a1a1a; } "
                "QSlider::groove:horizontal { background: #d0d0d0; } "
                "QSlider::handle:horizontal { background: #606060; } "
            )
            app.setStyleSheet(light_css)
        else:
            app.setStyleSheet("")

    def _help_open_rules_tab(self):
        """Help menu: show Rules tab and switch to it."""
        self._open_main_tab_by_title("Rules")

    def _help_open_vehicles_tab(self):
        """Help menu: show Vehicles tab and switch to it."""
        self._open_main_tab_by_title("Vehicles")

    def _menu_advance_year(self):
        """Menu action: Advance year (same as End Year button)"""
        if self.operations:
            self.advance_year_button_clicked()
    
    def _menu_refresh_displays(self):
        """Menu action: Refresh all displays"""
        if self.operations:
            self.refresh_all_displays()

    def _on_view_changed(self):
        """View menu: map display options changed - refresh map."""
        if self.operations and hasattr(self, 'DisplayMapInfo'):
            self.DisplayMapInfo()

    @staticmethod
    def _player_main_tab_widget(d):
        """The widget shown as a player's top-level tab: the wrapper holding the map and
        sub-tabs for a player's own tab, the bare sub-tab widget for other players."""
        if not isinstance(d, dict):
            return None
        return d.get('player_root') or d.get('player_tabs')

    def changeEvent(self, event):
        """Keep window within screen bounds when window state changes."""
        super().changeEvent(event)
        if event.type() == event.Type.WindowStateChange:
            self._refresh_screen_geometry()
            if not (self.windowState() & Qt.WindowState.WindowMaximized):
                self.setMinimumSize(0, 0)
            from PyQt6.QtCore import QTimer
            QTimer.singleShot(0, self._clamp_window_to_screen)

    def resizeEvent(self, event):
        """Refresh elided status labels and keep Leaflet sized to the map view."""
        super().resizeEvent(event)
        self._invalidate_all_map_web_views()
        if self.operations and getattr(self, 'status_money_labels', None):
            try:
                self.update_status_bar()
            except Exception:
                pass

    def _update_propose_merge_action(self):
        """Update Propose Merge menu action and Law tab buttons enabled state. Propose Merge is available at any time when there is at least one merge target."""
        if hasattr(self, 'propose_merge_action'):
            try:
                enabled = False
                if self.operations and getattr(self.operations.game, 'merge_enabled', False):
                    cp = self.operations.get_current_player(self.current_player_index)
                    if cp and not getattr(cp, 'is_ai', False) and not self.operations.is_player_eliminated(cp):
                        effective = self.operations.get_effective_player(cp)
                        if effective:
                            targets = self.operations.get_merge_targets(effective)
                            enabled = len(targets) > 0
                self.propose_merge_action.setEnabled(enabled)
            except RuntimeError:
                pass
        # Update each player tab's Propose Merge button (Law tab) - guard against deleted widgets
        if hasattr(self, 'player_tabs_dict') and self.operations and getattr(self.operations.game, 'merge_enabled', False):
            for pid, d in list(self.player_tabs_dict.items()):
                if not isinstance(d, dict):
                    continue
                btn = d.get('propose_merge_btn')
                if btn is None:
                    continue
                try:
                    p = next((pl for pl in self.operations.get_players() if self.operations.get_player_id(pl) == pid), None)
                    if p is None or getattr(p, 'is_ai', False) or self.operations.is_player_eliminated(p):
                        btn.setEnabled(False)
                        continue
                    effective = self.operations.get_effective_player(p)
                    if not effective:
                        btn.setEnabled(False)
                        continue
                    targets = self.operations.get_merge_targets(effective)
                    btn.setEnabled(len(targets) > 0)
                except RuntimeError:
                    pass

    def _on_propose_merge_clicked(self, player=None):
        """Handle Propose Merge - show dialog to pick a company (AI or human) to merge with. Available at any time from the Law tab."""
        if not self.operations or not getattr(self.operations.game, 'merge_enabled', False):
            return
        cp = player if player is not None else self.operations.get_current_player(self.current_player_index)
        if not cp or getattr(cp, 'is_ai', False) or self.operations.is_player_eliminated(cp):
            return
        effective = self.operations.get_effective_player(cp)
        if not effective:
            return
        targets = self.operations.get_merge_targets(effective)
        if not targets:
            QMessageBox.information(self, "Propose Merge", "No other companies are available to merge with.")
            return
        def label(p):
            name = self.operations.get_player_name(p)
            suffix = " (AI)" if getattr(p, 'is_ai', False) else ""
            if self.operations.is_player_desperate(p):
                suffix += " — desperate, will accept"
            return f"{name}{suffix}"
        if len(targets) == 1:
            other = targets[0]
            reply = QMessageBox.question(
                self, "Propose Merge",
                f"Propose merger with {label(other)}? You will acquire all their assets."
                + (" They are desperate and will accept." if self.operations.is_player_desperate(other) else ""),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No
            )
            if reply == QMessageBox.StandardButton.Yes:
                result = self.operations.submit_move(effective, 'merge', target=other)
                if result.get('success'):
                    self.add_message(f"You merged with {result['target_name']}. All their assets are now yours.")
                    QMessageBox.information(self, "Merger Complete", f"You have merged with {result['target_name']}. All their assets are now yours.")
                    self.refresh_all_displays()
        else:
            names = [label(p) for p in targets]
            name, ok = QInputDialog.getItem(
                self, "Propose Merge", "Select company to merge with:",
                names, 0, False
            )
            if ok and name:
                other = next(p for p in targets if label(p) == name)
                result = self.operations.submit_move(effective, 'merge', target=other)
                if result.get('success'):
                    self.add_message(f"You merged with {result['target_name']}. All their assets are now yours.")
                    QMessageBox.information(self, "Merger Complete", f"You have merged with {result['target_name']}. All their assets are now yours.")
                    self.refresh_all_displays()
    
    def on_new_game_clicked(self):
        """Handle New Game menu action - reset to game setup screen"""
        self._winner_announced = False
        if self.operations is not None:
            reply = QMessageBox.question(
                self,
                "New Game",
                "Are you sure you want to start a new game? This will end the current game.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No
            )
            if reply != QMessageBox.StandardButton.Yes:
                return
        
        if getattr(self, 'is_network_mode', False):
            self._cleanup_network()
        
        self.operations = None
        from inflation_utils import clear_inflation_rate_multiplier
        clear_inflation_rate_multiplier()
        self._park_status_bar()
        while self.tabs.count() > 1:
            self.tabs.removeTab(1)
        self.player_tabs_dict = {}
        self._player_tabs_keepalive = []
        self.current_player_index = 0
        if self.status_bar:
            # Remove the whole status column; the next game builds a fresh one.
            status_messages = getattr(self, 'status_messages_list', None)
            if status_messages and status_messages in self._message_widgets:
                self._message_widgets.remove(status_messages)
            self.status_messages_list = None
            self.status_bar.setParent(None)
            self.status_bar.deleteLater()
            self.status_bar = None
            self.status_bar_layout = None
        
        self.status_year_label = None
        self.status_money_labels = {}
        self.status_end_year_btn = None
        self.status_end_year_timer_label = None
        self.tabs.setCurrentIndex(0)
        self._station_creation_state = {}
        self.advance_year_action.setEnabled(False)
        self.refresh_displays_action.setEnabled(False)
        if hasattr(self, 'game_settings_action'):
            self.game_settings_action.setEnabled(False)
        if hasattr(self, 'game_open_news_log_action'):
            self.game_open_news_log_action.setEnabled(False)
        if hasattr(self, 'game_open_ai_watch_action'):
            self.game_open_ai_watch_action.setEnabled(False)

    def _cleanup_network(self):
        """Disconnect client, stop network thread, and stop local server if running."""
        if getattr(self, 'network_client', None):
            try:
                self.network_client.disconnect_from_server()
            except Exception:
                pass
            self.network_client = None
        network_thread = getattr(self, 'network_thread', None)
        if network_thread is not None:
            try:
                if network_thread.isRunning():
                    network_thread.wait(2000)
            except Exception:
                pass
            self.network_thread = None
        self.network_session_id = None
        server_proc = getattr(self, '_local_server_process', None)
        if server_proc is not None:
            try:
                if server_proc.poll() is None:
                    server_proc.terminate()
                    try:
                        server_proc.wait(timeout=3)
                    except Exception:
                        server_proc.kill()
            except Exception:
                pass
            self._local_server_process = None

    def _exit_to_main_menu(self, skip_confirm=False):
        """Leave current session and return to the initial game mode selection screen."""
        if not skip_confirm and self.operations is not None:
            reply = QMessageBox.question(
                self,
                "Exit to Main Menu",
                "Leave the current game and return to the main menu?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return
        self._cleanup_network()
        self.hide()
        dialog = GameModeDialog()
        if dialog.exec() == QDialog.DialogCode.Accepted:
            if dialog.choice == 'local':
                new_window = MainWindow()
            elif dialog.choice == 'network':
                new_window = NetworkedMainWindow(network_mode=True)
            else:
                self.close()
                QApplication.instance().quit()
                return
            new_window.show()
            new_window.raise_()
            new_window.activateWindow()
        else:
            QApplication.instance().quit()
        self.close()

    def SetupGameTab(self):
        from map_preset_loader import (
            list_new_game_presets, get_map_display_name, get_new_game_default_preset,
        )
        from game_presets import (
            MARKETPLACE_YEARS_VISIBLE,
            LINE_BUILD_SPEED_MULTIPLIER,
            CONSTRUCTION_COST_MULTIPLIER,
            MARKETPLACE_BULK_DISCOUNT_PERCENT,
            MARKETPLACE_BULK_DISCOUNT_THRESHOLD,
            MARKETPLACE_RAILCARS_PER_PLAYER_FACTOR,
            AI_MERGE_MIN_TURNS_TO_LIVE_FOR_ACCEPT,
            AI_MERGE_MIN_YEARS_BEFORE_CONSIDER,
            AI_MERGE_AUTO_FAIL_FIRST_N_YEARS,
            AI_MERGE_HEALTHY_PROFIT_THRESHOLD_PCT,
            AI_MERGE_REJECT_CHANCE_PCT,
            WAR_START_CHANCE_PER_YEAR,
            WAR_END_CHANCE_PER_YEAR,
            WAR_WORKER_DRAFT_CHANCE_PER_YEAR,
            WAR_NEW_WORKER_COST_MULTIPLIER,
        )
        settings_tabs = QTabWidget()
        # --- Map Settings tab ---
        map_settings_tab = QWidget()
        map_settings_layout = QVBoxLayout()
        map_settings_tab.setLayout(map_settings_layout)
        map_settings_layout.addWidget(QLabel("Map Settings"))
        map_type_layout = QHBoxLayout()
        map_type_layout.addWidget(QLabel("Map Type:"))
        self.map_type_combo = QComboBox()
        self._map_preset_names = []
        self._map_display_names = []
        for preset_name in list_new_game_presets():
            display_name = get_map_display_name(preset_name) or preset_name.replace("_", " ").title()
            self._map_preset_names.append(preset_name)
            self._map_display_names.append(display_name)
        if not self._map_preset_names:
            self._map_preset_names = [DEFAULT_PRESET_NAME]
            self._map_display_names = [DEFAULT_PRESET_NAME.title()]
        self.map_type_combo.addItems(self._map_display_names)
        _preferred = get_new_game_default_preset()
        default_map_index = (
            self._map_preset_names.index(_preferred) if _preferred in self._map_preset_names else 0
        )
        self.map_type_combo.setCurrentIndex(default_map_index)
        map_type_layout.addWidget(self.map_type_combo)
        map_settings_layout.addLayout(map_type_layout)
        map_size_layout = QHBoxLayout()
        map_size_layout.addWidget(QLabel("Map Width:"))
        self.map_width_spin = QSpinBox()
        self.map_width_spin.setMinimum(10)
        self.map_width_spin.setMaximum(200)
        self.map_width_spin.setValue(100)
        map_size_layout.addWidget(self.map_width_spin)
        map_size_layout.addWidget(QLabel("Map Height:"))
        self.map_height_spin = QSpinBox()
        self.map_height_spin.setMinimum(10)
        self.map_height_spin.setMaximum(200)
        self.map_height_spin.setValue(75)
        map_size_layout.addWidget(self.map_height_spin)
        map_settings_layout.addLayout(map_size_layout)
        self.counterfactual_population_checkbox = QCheckBox("Counterfactual population")
        self.counterfactual_population_checkbox.setChecked(True)
        self.counterfactual_population_checkbox.setToolTip(
            "On: the major population centers are drawn at random from approved places on the map, one of "
            "them the largest, with people spread around each in a bell curve. Airports, stadiums and other "
            "special locations, some hypothetical, appear once enough people live around them.\n"
            "Off: people start where they lived in 1830 and places grow as in history.\n"
            "Only for New York City and New York Metropolitan Zone.")
        map_settings_layout.addWidget(self.counterfactual_population_checkbox)
        self.counterfactual_streets_checkbox = QCheckBox("Counterfactual street construction")
        self.counterfactual_streets_checkbox.setChecked(True)
        self.counterfactual_streets_checkbox.setToolTip(
            "On: streets are built once enough people live in the area, so there are no roads between far towns "
            "at first. Avenues come with the towns; highways, bridges and tunnels never before their historical "
            "years. Side streets end at "
            "ground-level train tracks that were there first; main roads go through. Very crowded places without "
            "enough real streets get a new street grid.\n"
            "Off: every street opens in its historical year.\n"
            "Only for New York City and New York Metropolitan Zone.")
        map_settings_layout.addWidget(self.counterfactual_streets_checkbox)

        def _settings_for_map(index):
            from map_preset_loader import _preset_hook, get_preset_road_data_file
            name = self._map_preset_names[index] if 0 <= index < len(self._map_preset_names) else None
            self.counterfactual_population_checkbox.setEnabled(bool(name and _preset_hook(name, 'POPULATION_CENTERS')))
            self.counterfactual_streets_checkbox.setEnabled(bool(name and get_preset_road_data_file(name)))
        self.map_type_combo.currentIndexChanged.connect(_settings_for_map)
        _settings_for_map(self.map_type_combo.currentIndex())
        settings_tabs.addTab(_wrap_settings_tab_scroll(map_settings_tab), "Map")
        # --- AI Settings tab ---
        ai_settings_tab = QWidget()
        ai_settings_layout = QVBoxLayout()
        ai_settings_tab.setLayout(ai_settings_layout)
        ai_settings_layout.addWidget(QLabel("AI Settings"))
        self.ai_watch_checkbox = QCheckBox("Enable AI Watch tab (shows AI actions during End Year)")
        self.ai_watch_checkbox.setChecked(False)
        self.ai_watch_checkbox.setToolTip("Only available when the game has AI players. Must be set before starting.")
        ai_settings_layout.addWidget(self.ai_watch_checkbox)
        self.ai_debug_notifications_checkbox = QCheckBox("AI debug notifications (report AI logic bugs)")
        self.ai_debug_notifications_checkbox.setChecked(True)
        self.ai_debug_notifications_checkbox.setToolTip(
            "When enabled, shows warnings when the AI fails to expand despite surplus cash, "
            "street build failures, idle turns, and similar issues."
        )
        ai_settings_layout.addWidget(self.ai_debug_notifications_checkbox)
        ai_min_pop_layout = QHBoxLayout()
        ai_min_pop_layout.addWidget(QLabel("AI min population for build:"))
        self.ai_min_population_spin = QSpinBox()
        self.ai_min_population_spin.setMinimum(0)
        self.ai_min_population_spin.setMaximum(100000)
        self.ai_min_population_spin.setValue(100)
        self.ai_min_population_spin.setToolTip("AI will only build lines connecting population points with at least this population (default 100)")
        ai_min_pop_layout.addWidget(self.ai_min_population_spin)
        ai_settings_layout.addLayout(ai_min_pop_layout)
        ai_route_cand_layout = QHBoxLayout()
        ai_route_cand_layout.addWidget(QLabel("AI route candidate points:"))
        self.ai_route_candidate_count_spin = QSpinBox()
        self.ai_route_candidate_count_spin.setMinimum(2)
        self.ai_route_candidate_count_spin.setMaximum(24)
        self.ai_route_candidate_count_spin.setValue(8)
        self.ai_route_candidate_count_spin.setToolTip(
            "How many random populated map points the AI samples each build (default 8). "
            "Also scaled by the AI line-creation randomness factor."
        )
        ai_route_cand_layout.addWidget(self.ai_route_candidate_count_spin)
        ai_settings_layout.addLayout(ai_route_cand_layout)
        ai_settings_layout.addWidget(QLabel("Random AI spawn:"))
        self.random_ai_spawn_checkbox = QCheckBox("Random AI spawn (new AI joins periodically)")
        self.random_ai_spawn_checkbox.setChecked(True)
        self.random_ai_spawn_checkbox.setToolTip("When enabled, a new AI player joins the game at random intervals.")
        ai_settings_layout.addWidget(self.random_ai_spawn_checkbox)
        ai_spawn_interval_layout = QHBoxLayout()
        ai_spawn_interval_layout.addWidget(QLabel("Average spawn interval (years):"))
        self.random_ai_spawn_interval_spin = QSpinBox()
        self.random_ai_spawn_interval_spin.setMinimum(5)
        self.random_ai_spawn_interval_spin.setMaximum(200)
        self.random_ai_spawn_interval_spin.setValue(30)
        self.random_ai_spawn_interval_spin.setToolTip("Average years between new AI joining (default 30)")
        ai_spawn_interval_layout.addWidget(self.random_ai_spawn_interval_spin)
        ai_settings_layout.addLayout(ai_spawn_interval_layout)
        settings_tabs.addTab(_wrap_settings_tab_scroll(ai_settings_tab), "AI")
        # --- Player Settings tab ---
        player_settings_tab = QWidget()
        player_settings_layout = QVBoxLayout()
        player_settings_tab.setLayout(player_settings_layout)
        self.player_settings_layout = player_settings_layout
        player_settings_layout.addWidget(QLabel("Player Settings"))
        player_settings_layout.addWidget(QLabel("Number of players:"))
        self.player_count_spin = QSpinBox()
        self.player_count_spin.setMinimum(1)
        self.player_count_spin.setMaximum(8)
        self.player_count_spin.setValue(4)
        self.player_count_spin.valueChanged.connect(self.rebuild_player_name_fields)
        player_settings_layout.addWidget(self.player_count_spin)
        human_count_layout = QHBoxLayout()
        human_count_layout.addWidget(QLabel("Number of human players:"))
        self.human_count_spin = QSpinBox()
        self.human_count_spin.setMinimum(0)   # 0: an all-AI game to watch
        self.human_count_spin.setMaximum(8)
        self.human_count_spin.setValue(1)
        human_count_layout.addWidget(self.human_count_spin)
        human_count_layout.addWidget(QLabel("(AI players = total - human)"))
        player_settings_layout.addLayout(human_count_layout)
        self.human_count_spin.valueChanged.connect(lambda v: self.rebuild_player_name_fields(self.player_count_spin.value()))
        starting_money_layout = QHBoxLayout()
        starting_money_layout.addWidget(QLabel("Starting Money per Player: $"))
        self.starting_money_spin = QSpinBox()
        self.starting_money_spin.setMinimum(1000)
        self.starting_money_spin.setMaximum(1000000)
        self.starting_money_spin.setValue(STARTING_MONEY)
        self.starting_money_spin.setSingleStep(1000)
        starting_money_layout.addWidget(self.starting_money_spin)
        player_settings_layout.addLayout(starting_money_layout)
        set_all_difficulty_layout = QHBoxLayout()
        set_all_difficulty_layout.addWidget(QLabel("Set all AI difficulty:"))
        self.set_all_ai_difficulty_combo = QComboBox()
        self.set_all_ai_difficulty_combo.addItems(["Easy", "Medium", "Hard", "Challenge"])
        from game_presets import AI_DEFAULT_DIFFICULTY
        self.set_all_ai_difficulty_combo.setCurrentText(AI_DEFAULT_DIFFICULTY.capitalize())
        self.set_all_ai_difficulty_combo.setToolTip(
            "Applies to every AI player below and sets the default for random AI spawns."
        )
        self.set_all_ai_difficulty_combo.currentIndexChanged.connect(self._on_set_all_ai_difficulty_changed)
        set_all_difficulty_layout.addWidget(self.set_all_ai_difficulty_combo)
        set_all_difficulty_layout.addStretch()
        player_settings_layout.addLayout(set_all_difficulty_layout)
        player_settings_layout.addWidget(QLabel("Player names and AI settings (focus/difficulty for each AI):"))
        self.names_container = QVBoxLayout()
        self.name_edits = []
        self.ai_focus_combos = []
        self.ai_difficulty_combos = []
        self.rebuild_player_name_fields(self.player_count_spin.value())
        player_settings_layout.addLayout(self.names_container)
        settings_tabs.addTab(_wrap_settings_tab_scroll(player_settings_tab), "Players")
        # --- Game Settings tab ---
        game_settings_tab = QWidget()
        game_settings_layout = QVBoxLayout()
        game_settings_tab.setLayout(game_settings_layout)
        game_settings_layout.addWidget(QLabel("Game Settings"))
        from ruleset_loader import (
            DEFAULT_RULESET_NAME,
            ensure_rulesets_layout,
            list_rulesets,
            set_active_ruleset,
        )
        ensure_rulesets_layout()
        set_active_ruleset(DEFAULT_RULESET_NAME)
        ruleset_layout = QHBoxLayout()
        ruleset_layout.addWidget(QLabel("Ruleset:"))
        self.game_ruleset_combo = QComboBox()
        for rs_name in list_rulesets():
            self.game_ruleset_combo.addItem(rs_name)
        default_idx = self.game_ruleset_combo.findText(DEFAULT_RULESET_NAME)
        if default_idx >= 0:
            self.game_ruleset_combo.setCurrentIndex(default_idx)
        self.game_ruleset_combo.setToolTip("Rules and vehicles for new games. Duplicate default to customize.")
        self.game_ruleset_combo.currentTextChanged.connect(self._on_game_settings_ruleset_changed)
        ruleset_layout.addWidget(self.game_ruleset_combo, 1)
        manage_ruleset_btn = QPushButton("Manage Rulesets…")
        manage_ruleset_btn.clicked.connect(self._open_ruleset_editor_from_settings)
        ruleset_layout.addWidget(manage_ruleset_btn)
        game_settings_layout.addLayout(ruleset_layout)
        replenishment_layout = QHBoxLayout()
        replenishment_layout.addWidget(QLabel("Worker Replenishment Rate:"))
        self.replenishment_rate_spin = QDoubleSpinBox()
        self.replenishment_rate_spin.setMinimum(0.1)
        self.replenishment_rate_spin.setMaximum(5.0)
        self.replenishment_rate_spin.setValue(1.0)
        self.replenishment_rate_spin.setSingleStep(0.1)
        self.replenishment_rate_spin.setDecimals(1)
        replenishment_layout.addWidget(self.replenishment_rate_spin)
        replenishment_layout.addWidget(QLabel("(1.0 = normal, 2.0 = double, 0.5 = half)"))
        game_settings_layout.addLayout(replenishment_layout)
        disaster_frequency_layout = QHBoxLayout()
        disaster_frequency_layout.addWidget(QLabel("Natural Disaster Frequency:"))
        self.disaster_frequency_spin = QDoubleSpinBox()
        self.disaster_frequency_spin.setMinimum(0.1)
        self.disaster_frequency_spin.setMaximum(5.0)
        self.disaster_frequency_spin.setValue(1.0)
        self.disaster_frequency_spin.setSingleStep(0.1)
        self.disaster_frequency_spin.setDecimals(1)
        disaster_frequency_layout.addWidget(self.disaster_frequency_spin)
        disaster_frequency_layout.addWidget(QLabel("(1.0 = normal, 2.0 = twice as often, 0.5 = half)"))
        game_settings_layout.addLayout(disaster_frequency_layout)
        game_settings_layout.addWidget(QLabel("War (random world events; checked each year at End Year):"))
        war_start_layout = QHBoxLayout()
        war_start_layout.addWidget(QLabel("Start chance per year (%):"))
        self.war_start_chance_spin = QSpinBox()
        self.war_start_chance_spin.setRange(0, 100)
        self.war_start_chance_spin.setValue(int(round(WAR_START_CHANCE_PER_YEAR * 100)))
        war_start_layout.addWidget(self.war_start_chance_spin)
        war_start_layout.addStretch()
        game_settings_layout.addLayout(war_start_layout)
        war_end_layout = QHBoxLayout()
        war_end_layout.addWidget(QLabel("End chance per year while at war (%):"))
        self.war_end_chance_spin = QSpinBox()
        self.war_end_chance_spin.setRange(0, 100)
        self.war_end_chance_spin.setValue(int(round(WAR_END_CHANCE_PER_YEAR * 100)))
        war_end_layout.addWidget(self.war_end_chance_spin)
        war_end_layout.addStretch()
        game_settings_layout.addLayout(war_end_layout)
        war_draft_layout = QHBoxLayout()
        war_draft_layout.addWidget(QLabel("Worker draft event chance per war year (%):"))
        self.war_draft_chance_spin = QSpinBox()
        self.war_draft_chance_spin.setRange(0, 100)
        self.war_draft_chance_spin.setValue(int(round(WAR_WORKER_DRAFT_CHANCE_PER_YEAR * 100)))
        war_draft_layout.addWidget(self.war_draft_chance_spin)
        war_draft_layout.addStretch()
        game_settings_layout.addLayout(war_draft_layout)
        war_cost_layout = QHBoxLayout()
        war_cost_layout.addWidget(QLabel("New worker hire cost multiplier during war:"))
        self.war_worker_cost_multiplier_spin = QDoubleSpinBox()
        self.war_worker_cost_multiplier_spin.setRange(1.0, 3.0)
        self.war_worker_cost_multiplier_spin.setSingleStep(0.05)
        self.war_worker_cost_multiplier_spin.setDecimals(2)
        self.war_worker_cost_multiplier_spin.setValue(WAR_NEW_WORKER_COST_MULTIPLIER)
        war_cost_layout.addWidget(self.war_worker_cost_multiplier_spin)
        war_cost_layout.addStretch()
        game_settings_layout.addLayout(war_cost_layout)
        line_speed_layout = QHBoxLayout()
        line_speed_layout.addWidget(QLabel("Line Build Speed:"))
        self.line_build_speed_spin = QDoubleSpinBox()
        self.line_build_speed_spin.setMinimum(0.5)
        self.line_build_speed_spin.setMaximum(5.0)
        self.line_build_speed_spin.setValue(LINE_BUILD_SPEED_MULTIPLIER)
        self.line_build_speed_spin.setSingleStep(0.25)
        self.line_build_speed_spin.setDecimals(2)
        line_speed_layout.addWidget(self.line_build_speed_spin)
        line_speed_layout.addWidget(QLabel("(1.00 = normal, 2.00 = lines build in half the time)"))
        game_settings_layout.addLayout(line_speed_layout)
        construction_cost_layout = QHBoxLayout()
        construction_cost_layout.addWidget(QLabel("Construction cost multiplier:"))
        self.construction_cost_multiplier_spin = QDoubleSpinBox()
        self.construction_cost_multiplier_spin.setMinimum(0.25)
        self.construction_cost_multiplier_spin.setMaximum(10.0)
        self.construction_cost_multiplier_spin.setValue(CONSTRUCTION_COST_MULTIPLIER)
        self.construction_cost_multiplier_spin.setSingleStep(0.25)
        self.construction_cost_multiplier_spin.setDecimals(2)
        self.construction_cost_multiplier_spin.setToolTip(
            "Multiplier for all construction (lines, extensions, stations, upgrades, ferries). 1.00 = the normal price."
        )
        construction_cost_layout.addWidget(self.construction_cost_multiplier_spin)
        game_settings_layout.addLayout(construction_cost_layout)
        game_settings_layout.addWidget(QLabel("Mergers:"))
        self.merge_enabled_checkbox = QCheckBox("Allow mergers (master switch)")
        self.merge_enabled_checkbox.setChecked(True)
        self.merge_enabled_checkbox.setToolTip("When unchecked, no mergers are allowed.")
        game_settings_layout.addWidget(self.merge_enabled_checkbox)
        self.merge_human_human_checkbox = QCheckBox("Allow mergers between humans")
        self.merge_human_human_checkbox.setChecked(True)
        self.merge_human_human_checkbox.setToolTip("When enabled, two human players can merge; both then control the merged company from their own tab/device.")
        game_settings_layout.addWidget(self.merge_human_human_checkbox)
        self.merge_ai_ai_checkbox = QCheckBox("Allow mergers between AIs")
        self.merge_ai_ai_checkbox.setChecked(True)
        self.merge_ai_ai_checkbox.setToolTip("When enabled, desperate AIs can merge with other AIs (e.g. doomed-merge).")
        game_settings_layout.addWidget(self.merge_ai_ai_checkbox)
        self.merge_ai_human_checkbox = QCheckBox("Allow mergers between humans and AIs")
        self.merge_ai_human_checkbox.setChecked(True)
        self.merge_ai_human_checkbox.setToolTip("When enabled, humans can propose merger with desperate AIs (and vice versa).")
        game_settings_layout.addWidget(self.merge_ai_human_checkbox)
        merge_healthy_layout = QHBoxLayout()
        merge_healthy_layout.addWidget(QLabel("AI healthy profit threshold %:"))
        self.merge_ai_healthy_threshold_spin = QDoubleSpinBox()
        self.merge_ai_healthy_threshold_spin.setMinimum(0)
        self.merge_ai_healthy_threshold_spin.setMaximum(100)
        self.merge_ai_healthy_threshold_spin.setValue(float(AI_MERGE_HEALTHY_PROFIT_THRESHOLD_PCT))
        self.merge_ai_healthy_threshold_spin.setSuffix("%")
        self.merge_ai_healthy_threshold_spin.setToolTip("If AI is not losing more than this % of its profit this year, it auto-rejects merger.")
        merge_healthy_layout.addWidget(self.merge_ai_healthy_threshold_spin)
        game_settings_layout.addLayout(merge_healthy_layout)
        merge_reject_layout = QHBoxLayout()
        merge_reject_layout.addWidget(QLabel("AI reject merger chance %:"))
        self.merge_ai_reject_chance_spin = QDoubleSpinBox()
        self.merge_ai_reject_chance_spin.setMinimum(0)
        self.merge_ai_reject_chance_spin.setMaximum(100)
        self.merge_ai_reject_chance_spin.setValue(float(AI_MERGE_REJECT_CHANCE_PCT))
        self.merge_ai_reject_chance_spin.setSuffix("%")
        self.merge_ai_reject_chance_spin.setToolTip("When not healthy, AI rejects merger with this probability (e.g. 90% = reject 9 out of 10).")
        merge_reject_layout.addWidget(self.merge_ai_reject_chance_spin)
        game_settings_layout.addLayout(merge_reject_layout)
        merge_ttl_layout = QHBoxLayout()
        merge_ttl_layout.addWidget(QLabel("AI auto-reject merge if turns to live >"))
        self.merge_ai_min_turns_to_live_spin = QSpinBox()
        self.merge_ai_min_turns_to_live_spin.setMinimum(0)
        self.merge_ai_min_turns_to_live_spin.setMaximum(200)
        self.merge_ai_min_turns_to_live_spin.setValue(int(AI_MERGE_MIN_TURNS_TO_LIVE_FOR_ACCEPT))
        self.merge_ai_min_turns_to_live_spin.setToolTip(
            "AI rejects merger offers when projected survival at current loss rate exceeds this many turns."
        )
        merge_ttl_layout.addWidget(self.merge_ai_min_turns_to_live_spin)
        merge_ttl_layout.addWidget(QLabel("turns"))
        merge_ttl_layout.addStretch()
        game_settings_layout.addLayout(merge_ttl_layout)
        merge_early_layout = QHBoxLayout()
        merge_early_layout.addWidget(QLabel("AI years before considering merge:"))
        self.merge_ai_min_years_before_consider_spin = QSpinBox()
        self.merge_ai_min_years_before_consider_spin.setMinimum(0)
        self.merge_ai_min_years_before_consider_spin.setMaximum(50)
        self.merge_ai_min_years_before_consider_spin.setValue(int(AI_MERGE_MIN_YEARS_BEFORE_CONSIDER))
        self.merge_ai_min_years_before_consider_spin.setToolTip(
            "Calendar years since game start before AI runs merge logic (proposals, AI–AI merges, desperate merge)."
        )
        merge_early_layout.addWidget(self.merge_ai_min_years_before_consider_spin)
        merge_early_layout.addWidget(QLabel("Auto-fail AI merges first N years:"))
        self.merge_ai_auto_fail_first_n_years_spin = QSpinBox()
        self.merge_ai_auto_fail_first_n_years_spin.setMinimum(0)
        self.merge_ai_auto_fail_first_n_years_spin.setMaximum(50)
        self.merge_ai_auto_fail_first_n_years_spin.setValue(int(AI_MERGE_AUTO_FAIL_FIRST_N_YEARS))
        self.merge_ai_auto_fail_first_n_years_spin.setToolTip(
            "While elapsed years since start are below this, any merger involving an AI is rejected."
        )
        merge_early_layout.addWidget(self.merge_ai_auto_fail_first_n_years_spin)
        merge_early_layout.addStretch()
        game_settings_layout.addLayout(merge_early_layout)
        inflation_layout = QHBoxLayout()
        inflation_layout.addWidget(QLabel("Inflation Rate:"))
        self.inflation_rate_spin = QDoubleSpinBox()
        self.inflation_rate_spin.setMinimum(0.25)
        self.inflation_rate_spin.setMaximum(3.0)
        self.inflation_rate_spin.setValue(1.0)
        self.inflation_rate_spin.setSingleStep(0.25)
        self.inflation_rate_spin.setDecimals(2)
        self.inflation_rate_spin.setToolTip("1.0 = default (10x by 2050). 0.5 = half inflation, 2.0 = double.")
        inflation_layout.addWidget(self.inflation_rate_spin)
        inflation_layout.addWidget(QLabel("(1.0 = default, 0.5 = half, 2.0 = double)"))
        game_settings_layout.addLayout(inflation_layout)
        self.endless_game_checkbox = QCheckBox("No end year (keep playing after the last year)")
        self.endless_game_checkbox.setChecked(False)
        self.endless_game_checkbox.setToolTip(
            "Off: the game ends after its last year (2050) and the company with the most wealth wins.\n"
            "On: play goes on for ever; after the last year the population, and with it the riders, "
            "falls a little every year.")
        game_settings_layout.addWidget(self.endless_game_checkbox)
        from game_presets import LOBBY_DEFAULT_COST, LOBBY_DEFAULT_HIGH_CHANCE, LOBBY_MAX_CHANCE
        lobby_cost_layout = QHBoxLayout()
        lobby_cost_layout.addWidget(QLabel("Lobby cost (1830 dollars, rises with inflation): $"))
        self.lobby_cost_spin = QSpinBox()
        self.lobby_cost_spin.setRange(500, 100000)
        self.lobby_cost_spin.setSingleStep(500)
        self.lobby_cost_spin.setValue(LOBBY_DEFAULT_COST)
        self.lobby_cost_spin.setToolTip(
            "What a lobby for a Congress seat costs for the chance below; the lobby dialogs start at it.\n"
            "Lobbies for bigger things (the tiebreaker, permanent tax changes) cost more in proportion.")
        lobby_cost_layout.addWidget(self.lobby_cost_spin)
        lobby_cost_layout.addStretch()
        game_settings_layout.addLayout(lobby_cost_layout)
        lobby_chance_layout = QHBoxLayout()
        lobby_chance_layout.addWidget(QLabel("Chance a lobby paying that cost succeeds: "))
        self.lobby_high_chance_spin = QSpinBox()
        self.lobby_high_chance_spin.setRange(30, int(LOBBY_MAX_CHANCE * 100))
        self.lobby_high_chance_spin.setSuffix(" %")
        self.lobby_high_chance_spin.setValue(int(round(LOBBY_DEFAULT_HIGH_CHANCE * 100)))
        self.lobby_high_chance_spin.setToolTip(
            "Paying less gives a smaller chance (down to 20%); paying up to twice the cost raises it "
            f"to at most {int(LOBBY_MAX_CHANCE * 100)}%.")
        lobby_chance_layout.addWidget(self.lobby_high_chance_spin)
        lobby_chance_layout.addStretch()
        game_settings_layout.addLayout(lobby_chance_layout)
        settings_tabs.addTab(_wrap_settings_tab_scroll(game_settings_tab), "Game")
        game_tab_index = settings_tabs.indexOf(game_settings_tab)
        if game_tab_index > 0:
            settings_tabs.tabBar().moveTab(game_tab_index, 0)
        # --- Marketplace Settings tab ---
        marketplace_settings_tab = QWidget()
        marketplace_settings_layout = QVBoxLayout()
        marketplace_settings_tab.setLayout(marketplace_settings_layout)
        marketplace_settings_layout.addWidget(QLabel("Marketplace Settings"))
        marketplace_years_layout = QHBoxLayout()
        marketplace_years_layout.addWidget(QLabel("Marketplace Years Visible:"))
        self.marketplace_years_spin = QSpinBox()
        self.marketplace_years_spin.setMinimum(1)
        self.marketplace_years_spin.setMaximum(200)
        self.marketplace_years_spin.setValue(MARKETPLACE_YEARS_VISIBLE)
        marketplace_years_layout.addWidget(self.marketplace_years_spin)
        marketplace_years_layout.addWidget(QLabel("(years back to show items)"))
        marketplace_settings_layout.addLayout(marketplace_years_layout)
        bulk_discount_layout = QHBoxLayout()
        bulk_discount_layout.addWidget(QLabel("Bulk Discount %:"))
        self.bulk_discount_spin = QDoubleSpinBox()
        self.bulk_discount_spin.setMinimum(0)
        self.bulk_discount_spin.setMaximum(100)
        self.bulk_discount_spin.setValue(MARKETPLACE_BULK_DISCOUNT_PERCENT * 100)
        self.bulk_discount_spin.setSuffix("%")
        bulk_discount_layout.addWidget(self.bulk_discount_spin)
        bulk_discount_layout.addWidget(QLabel("(discount when buying 10+ items)"))
        marketplace_settings_layout.addLayout(bulk_discount_layout)
        bulk_threshold_layout = QHBoxLayout()
        bulk_threshold_layout.addWidget(QLabel("Bulk Discount Threshold:"))
        self.bulk_threshold_spin = QSpinBox()
        self.bulk_threshold_spin.setMinimum(2)
        self.bulk_threshold_spin.setMaximum(50)
        self.bulk_threshold_spin.setValue(MARKETPLACE_BULK_DISCOUNT_THRESHOLD)
        bulk_threshold_layout.addWidget(self.bulk_threshold_spin)
        bulk_threshold_layout.addWidget(QLabel("(min items for bulk discount)"))
        marketplace_settings_layout.addLayout(bulk_threshold_layout)
        railcars_factor_layout = QHBoxLayout()
        railcars_factor_layout.addWidget(QLabel("Railcars per player factor:"))
        self.railcars_per_player_factor_spin = QDoubleSpinBox()
        self.railcars_per_player_factor_spin.setMinimum(0.5)
        self.railcars_per_player_factor_spin.setMaximum(10.0)
        self.railcars_per_player_factor_spin.setSingleStep(0.5)
        self.railcars_per_player_factor_spin.setValue(MARKETPLACE_RAILCARS_PER_PLAYER_FACTOR)
        railcars_factor_layout.addWidget(self.railcars_per_player_factor_spin)
        railcars_factor_layout.addWidget(QLabel("(marketplace railcar count = players × factor)"))
        marketplace_settings_layout.addLayout(railcars_factor_layout)
        settings_tabs.addTab(_wrap_settings_tab_scroll(marketplace_settings_tab), "Marketplace")
        # --- Add settings tabs and action buttons ---
        self.settings_tabs = settings_tabs
        self.layout.addWidget(settings_tabs)
        # Settings take effect only when Apply is pressed (in a networked lobby, Apply also sends
        # them to the server and every connected window).
        apply_row = QHBoxLayout()
        self.apply_settings_button = QPushButton("Apply")
        self.apply_settings_button.setToolTip("Apply these settings (in a networked game: for everyone connected).")
        self.apply_settings_button.clicked.connect(self.on_apply_settings_clicked)
        apply_row.addWidget(self.apply_settings_button)
        self.apply_settings_status = QLabel("")
        self.apply_settings_status.setStyleSheet("color: #666;")
        apply_row.addWidget(self.apply_settings_status, 1)
        self.layout.addLayout(apply_row)
        # Networked lobby: which player this window is (filled in once connected).
        self.lobby_identity_label = QLabel("")
        self.lobby_identity_label.setStyleSheet("font-weight: bold; font-size: 14px; color: #1a5fb4;")
        self.lobby_identity_label.setVisible(False)
        self.layout.addWidget(self.lobby_identity_label)
        self.layout.addWidget(QLabel(""))
        self._applied_pregame = self._pregame_settings_snapshot()
        self._watch_pregame_changes()
        self._update_apply_status()
        self.load_game_button = QPushButton("Load Game")
        self.load_game_button.clicked.connect(self.on_load_game_clicked)
        self.layout.addWidget(self.load_game_button)
        self.start_game_button = QPushButton("Start Game")
        self.start_game_button.clicked.connect(self.on_start_game_clicked)
        self.layout.addWidget(self.start_game_button)
    
    def rebuild_player_name_fields(self, count):
        from PyQt6.QtWidgets import QLineEdit, QHBoxLayout, QWidget
        if hasattr(self, 'human_count_spin') and self.human_count_spin.value() > count:
            self.human_count_spin.setValue(count)
        human_count = self.human_count_spin.value() if hasattr(self, 'human_count_spin') else count
        if hasattr(self, 'ai_watch_checkbox'):
            self.ai_watch_checkbox.setVisible(human_count < count)
        # Preserve existing player names and AI settings before rebuild (so adding a player doesn't reset them)
        saved_names = []
        saved_focus_by_ai_index = []  # focus currentText for each existing AI player (by AI index 0,1,...)
        saved_difficulty_by_ai_index = []
        saved_specialty_by_ai_index = []
        if not hasattr(self, 'ai_specialty_combos'):
            self.ai_specialty_combos = []
        old_count = len(self.name_edits)
        old_human_count = self.human_count_spin.value() if hasattr(self, 'human_count_spin') else 0
        for i in range(old_count):
            txt = self.name_edits[i].text().strip()
            saved_names.append(txt if txt else f"Player{i+1}")
            if i >= old_human_count and i < len(getattr(self, 'ai_focus_combos', [])) and self.ai_focus_combos[i]:
                saved_focus_by_ai_index.append(self.ai_focus_combos[i].currentText())
                saved_difficulty_by_ai_index.append(self.ai_difficulty_combos[i].currentText())
                spec_combo = self.ai_specialty_combos[i] if i < len(self.ai_specialty_combos) else None
                saved_specialty_by_ai_index.append(spec_combo.currentText() if spec_combo else "Random")
        while self.names_container.count():
            item = self.names_container.takeAt(0)
            if item.widget():
                item.widget().setParent(None)
        self.name_edits.clear()
        self.ai_focus_combos.clear()
        self.ai_specialty_combos.clear()
        if hasattr(self, 'ai_difficulty_combos'):
            self.ai_difficulty_combos.clear()
        from ai_specialties import LABELS as _SPEC_LABELS, SPECIALTIES as _SPECIALTIES
        specialty_items = ["Random"] + [_SPEC_LABELS[s] for s in _SPECIALTIES]
        human_count = self.human_count_spin.value() if hasattr(self, 'human_count_spin') else count
        focus_items = ["Random", "Lobbying", "Marketplace", "Line expansion", "Balanced"]
        difficulty_items = ["Easy", "Medium", "Hard", "Challenge"]
        for i in range(count):
            label = QLabel(f"Player {i+1} name:")
            edit = QLineEdit()
            name = saved_names[i] if i < len(saved_names) else f"Player{i+1}"
            edit.setText(name)
            edit.setPlaceholderText(f"Player{i+1}")
            self.names_container.addWidget(label)
            self.names_container.addWidget(edit)
            edit._seat_label = label
            self.name_edits.append(edit)
            if i >= human_count:
                focus_row = QWidget()
                focus_layout = QHBoxLayout()
                focus_layout.setContentsMargins(0, 0, 0, 0)
                focus_row.setLayout(focus_layout)
                focus_layout.addWidget(QLabel(f"Player {i+1} (AI) focus:"))
                combo = QComboBox()
                combo.addItems(focus_items)
                ai_index = i - human_count
                focus_val = saved_focus_by_ai_index[ai_index] if ai_index < len(saved_focus_by_ai_index) else "Random"
                idx = focus_items.index(focus_val) if focus_val in focus_items else 0
                combo.setCurrentIndex(idx)
                focus_layout.addWidget(combo)
                focus_layout.addWidget(QLabel("Difficulty:"))
                diff_combo = QComboBox()
                diff_combo.addItems(difficulty_items)
                diff_val = saved_difficulty_by_ai_index[ai_index] if ai_index < len(saved_difficulty_by_ai_index) else (self.set_all_ai_difficulty_combo.currentText() if hasattr(self, 'set_all_ai_difficulty_combo') else "Easy")
                diff_idx = difficulty_items.index(diff_val) if diff_val in difficulty_items else 0
                diff_combo.setCurrentIndex(diff_idx)
                diff_combo.setToolTip("Hard = construction/marketplace discounts, lobby bonus. Easy = penalties.")
                focus_layout.addWidget(diff_combo)
                focus_layout.addWidget(QLabel("Line type:"))
                spec_combo = QComboBox()
                spec_combo.addItems(specialty_items)
                spec_val = saved_specialty_by_ai_index[ai_index] if ai_index < len(saved_specialty_by_ai_index) else "Random"
                spec_combo.setCurrentIndex(specialty_items.index(spec_val) if spec_val in specialty_items else 0)
                spec_combo.setToolTip(
                    "The kind of line this company specializes in (Random by default). A type the "
                    "chosen map does not allow is replaced by a random allowed one."
                )
                focus_layout.addWidget(spec_combo)
                focus_layout.addStretch()
                self.names_container.addWidget(focus_row)
                self.ai_focus_combos.append(combo)
                self.ai_difficulty_combos.append(diff_combo)
                self.ai_specialty_combos.append(spec_combo)
            else:
                self.ai_focus_combos.append(None)
                self.ai_difficulty_combos.append(None)
                self.ai_specialty_combos.append(None)
    
        if getattr(self, 'settings_tabs', None) is not None and hasattr(self, '_watch_pregame_changes'):
            self._watch_pregame_changes()
            self._update_apply_status()
        self._highlight_our_seat()

    def _our_pregame_seat(self):
        """The human seat (1, 2, ...) this window will control when the game starts, or None. A
        local game starts with the first company."""
        return 1

    def _highlight_our_seat(self) -> None:
        """Mark the company this window will control in the setup's Players sub-tab."""
        position = self._our_pregame_seat()
        seats = self.human_count_spin.value() if hasattr(self, 'human_count_spin') else 0
        for i, edit in enumerate(self.name_edits, 1):
            ours = i == position and i <= seats
            label = getattr(edit, '_seat_label', None)
            if label is not None:
                label.setText(f"Player {i} name (you):" if ours else f"Player {i} name:")
                label.setStyleSheet("font-weight: bold; color: #1a5fb4;" if ours else "")
            edit.setStyleSheet("QLineEdit { background-color: #cfe3ff; color: #000; font-weight: bold;"
                               " border: 2px solid #1a5fb4; }" if ours else "")

    def _on_set_all_ai_difficulty_changed(self):
        """Apply selected difficulty to all AI combos instantly."""
        level = self.set_all_ai_difficulty_combo.currentText() if hasattr(self, 'set_all_ai_difficulty_combo') else "Easy"
        for combo in getattr(self, 'ai_difficulty_combos', []):
            if combo is not None:
                idx = combo.findText(level)
                if idx >= 0:
                    combo.blockSignals(True)
                    combo.setCurrentIndex(idx)
                    combo.blockSignals(False)

    # --- New-game setup: Apply ----------------------------------------------------------------
    _PREGAME_WIDGET_TYPES = ('QSpinBox', 'QDoubleSpinBox', 'QComboBox', 'QCheckBox', 'QLineEdit', 'QSlider')

    def _pregame_widgets(self) -> dict:
        """{key: widget} for every setting on the new-game setup: the window's named settings
        widgets, and the player name boxes as name_edit_<n>."""
        tabs = getattr(self, 'settings_tabs', None)
        if tabs is None:
            return {}
        inside = set(id(w) for w in tabs.findChildren(QWidget))
        out = {}
        for attr, value in list(vars(self).items()):
            if attr.startswith('_') or not isinstance(value, QWidget):
                continue
            if type(value).__name__ in self._PREGAME_WIDGET_TYPES and id(value) in inside:
                out[attr] = value
        for i, edit in enumerate(getattr(self, 'name_edits', None) or []):
            if edit is not None:
                out[f'name_edit_{i}'] = edit
        return out

    @staticmethod
    def _widget_value(w):
        name = type(w).__name__
        if name in ('QSpinBox', 'QDoubleSpinBox', 'QSlider'):
            return w.value()
        if name == 'QComboBox':
            return w.currentText()
        if name == 'QCheckBox':
            return w.isChecked()
        if name == 'QLineEdit':
            return w.text()
        return None

    @staticmethod
    def _set_widget_value(w, value):
        name = type(w).__name__
        try:
            if name == 'QSpinBox' or name == 'QSlider':
                w.setValue(int(value))
            elif name == 'QDoubleSpinBox':
                w.setValue(float(value))
            elif name == 'QComboBox':
                i = w.findText(str(value))
                if i >= 0:
                    w.setCurrentIndex(i)
            elif name == 'QCheckBox':
                w.setChecked(bool(value))
            elif name == 'QLineEdit':
                w.setText(str(value))
        except (TypeError, ValueError):
            pass

    def _pregame_settings_snapshot(self) -> dict:
        return {k: self._widget_value(w) for k, w in self._pregame_widgets().items()}

    def _apply_pregame_snapshot(self, snapshot: dict) -> None:
        """Show a setup (e.g. one applied in another window): player counts first (they rebuild
        the name boxes), then the rest, then the names."""
        if not isinstance(snapshot, dict):
            return
        for key in ('player_count_spin', 'human_count_spin'):
            w = self._pregame_widgets().get(key)
            if w is not None and key in snapshot:
                self._set_widget_value(w, snapshot[key])
        widgets = self._pregame_widgets()
        for key, value in snapshot.items():
            if key in ('player_count_spin', 'human_count_spin') or key.startswith('name_edit_'):
                continue
            if key in widgets:
                self._set_widget_value(widgets[key], value)
        widgets = self._pregame_widgets()
        for key, value in snapshot.items():
            if key.startswith('name_edit_') and key in widgets:
                self._set_widget_value(widgets[key], value)
        self._watch_pregame_changes()

    def _watch_pregame_changes(self) -> None:
        """Keep the Apply status up to date as settings are changed (each widget once)."""
        for w in self._pregame_widgets().values():
            if getattr(w, '_pregame_watched', False):
                continue
            name = type(w).__name__
            signal = {'QSpinBox': 'valueChanged', 'QDoubleSpinBox': 'valueChanged', 'QSlider': 'valueChanged',
                      'QComboBox': 'currentIndexChanged', 'QCheckBox': 'toggled', 'QLineEdit': 'textChanged'}.get(name)
            if signal is None:
                continue
            getattr(w, signal).connect(lambda *_a: self._update_apply_status())
            w._pregame_watched = True

    def _pregame_has_unapplied_changes(self) -> bool:
        return self._pregame_settings_snapshot() != (getattr(self, '_applied_pregame', None) or {})

    def _update_apply_status(self) -> None:
        label = getattr(self, 'apply_settings_status', None)
        button = getattr(self, 'apply_settings_button', None)
        if hasattr(self, '_refresh_lobby_identity'):
            self._refresh_lobby_identity()   # (names in the setup may have changed)
        if label is None:
            return
        try:
            pending = self._pregame_has_unapplied_changes()
            label.setText("Changes not applied yet: press Apply." if pending else "All settings applied.")
            if button is not None:
                button.setEnabled(pending)
        except RuntimeError:
            pass

    def on_apply_settings_clicked(self) -> None:
        """Apply the setup (a networked lobby sends it to the server and every window)."""
        self._applied_pregame = self._pregame_settings_snapshot()
        self._send_applied_pregame()
        self._update_apply_status()

    def _send_applied_pregame(self) -> None:
        """(Networked lobby: see NetworkedMainWindow.)"""

    def _confirm_pregame_applied(self) -> bool:
        """Before starting: offer to apply changes made since the last Apply. False cancels."""
        if not getattr(self, 'settings_tabs', None) or not self._pregame_has_unapplied_changes():
            return True
        answer = QMessageBox.question(
            self, "Settings Not Applied",
            "Some settings were changed but not applied. Apply them before starting?\n\n"
            "Yes: apply and start. No: start with the settings last applied.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel,
        )
        if answer == QMessageBox.StandardButton.Cancel:
            return False
        if answer == QMessageBox.StandardButton.Yes:
            self.on_apply_settings_clicked()
        else:
            self._apply_pregame_snapshot(getattr(self, '_applied_pregame', None) or {})
            self._update_apply_status()
        return True

    def on_start_game_clicked(self):
        if not self._confirm_pregame_applied():
            return
        names, settings, ai_watch_enabled = self.collect_new_game_settings()
        self.start_game_with_players(names, ai_watch_enabled=ai_watch_enabled, **settings)

    def collect_new_game_settings(self) -> tuple[list[str], dict, bool]:
        """(player names, new_game_operations_kwargs settings, AI watch) from the setup tabs."""
        count = self.player_count_spin.value()
        names = []
        for i in range(count):
            if i < len(self.name_edits):
                txt = self.name_edits[i].text().strip()
            else:
                txt = f"Player{i+1}"
            if not txt:
                txt = f"Player{i+1}"
            names.append(txt)
        
        map_width = self.map_width_spin.value()
        map_height = self.map_height_spin.value()
        starting_money = self.starting_money_spin.value()
        worker_replenishment_rate = self.replenishment_rate_spin.value()
        natural_disaster_frequency = self.disaster_frequency_spin.value()
        marketplace_years_visible = self.marketplace_years_spin.value()
        line_build_speed = self.line_build_speed_spin.value() if hasattr(self, 'line_build_speed_spin') else None
        construction_cost_multiplier = self.construction_cost_multiplier_spin.value() if hasattr(self, 'construction_cost_multiplier_spin') else None
        bulk_discount = (self.bulk_discount_spin.value() / 100.0) if hasattr(self, 'bulk_discount_spin') else None
        bulk_threshold = self.bulk_threshold_spin.value() if hasattr(self, 'bulk_threshold_spin') else None
        railcars_per_player_factor = self.railcars_per_player_factor_spin.value() if hasattr(self, 'railcars_per_player_factor_spin') else None
        total = len(names)
        human_count = min(
            self.human_count_spin.value() if hasattr(self, 'human_count_spin') else total,
            total
        )
        ai_count = max(0, total - human_count)
        ai_indices = list(range(human_count, total)) if ai_count > 0 else []
        ai_focus_map = {"Random": None, "Lobbying": "lobbying", "Marketplace": "marketplace", "Line expansion": "line_expansion", "Balanced": "balanced"}
        ai_difficulty_map = {"Easy": "easy", "Medium": "medium", "Hard": "hard", "Challenge": "challenge"}
        ai_focus_per_player = {}
        ai_difficulty_per_player = {}
        ai_specialty_per_player = {}
        from ai_specialties import LABELS as _SPEC_LABELS
        _spec_by_label = {lbl: key for key, lbl in _SPEC_LABELS.items()}
        for i in ai_indices:
            spec_combos = getattr(self, 'ai_specialty_combos', [])
            if i < len(spec_combos) and spec_combos[i]:
                spec_val = _spec_by_label.get(spec_combos[i].currentText())
                if spec_val:
                    ai_specialty_per_player[i] = spec_val
            if i < len(getattr(self, 'ai_focus_combos', [])) and self.ai_focus_combos[i]:
                focus_val = ai_focus_map.get(self.ai_focus_combos[i].currentText(), None)
                if focus_val:
                    ai_focus_per_player[i] = focus_val
            if i < len(getattr(self, 'ai_difficulty_combos', [])) and self.ai_difficulty_combos[i]:
                diff_val = ai_difficulty_map.get(self.ai_difficulty_combos[i].currentText(), "easy")
                ai_difficulty_per_player[i] = diff_val
        ai_watch_enabled = ai_count > 0 and getattr(self, 'ai_watch_checkbox', None) and self.ai_watch_checkbox.isChecked()
        ai_debug_notifications_enabled = (
            getattr(self, 'ai_debug_notifications_checkbox', None) is None
            or self.ai_debug_notifications_checkbox.isChecked()
        )
        random_ai_spawn_enabled = getattr(self, 'random_ai_spawn_checkbox', None) and self.random_ai_spawn_checkbox.isChecked()
        endless_game = bool(getattr(self, 'endless_game_checkbox', None) and self.endless_game_checkbox.isChecked())
        lobby_cost = self.lobby_cost_spin.value() if hasattr(self, 'lobby_cost_spin') else None
        lobby_high_chance = (self.lobby_high_chance_spin.value() / 100.0
                             if hasattr(self, 'lobby_high_chance_spin') else None)
        random_ai_spawn_interval = self.random_ai_spawn_interval_spin.value() if hasattr(self, 'random_ai_spawn_interval_spin') else 30
        merge_enabled = getattr(self, 'merge_enabled_checkbox', None) and self.merge_enabled_checkbox.isChecked()
        merge_ai_ai_enabled = getattr(self, 'merge_ai_ai_checkbox', None) and self.merge_ai_ai_checkbox.isChecked()
        merge_ai_human_enabled = getattr(self, 'merge_ai_human_checkbox', None) and self.merge_ai_human_checkbox.isChecked()
        merge_human_human_enabled = getattr(self, 'merge_human_human_checkbox', None) and self.merge_human_human_checkbox.isChecked()
        inflation_rate = self.inflation_rate_spin.value() if hasattr(self, 'inflation_rate_spin') else 1.0
        ai_min_population = self.ai_min_population_spin.value() if hasattr(self, 'ai_min_population_spin') else 100
        ai_route_candidate_count = (
            self.ai_route_candidate_count_spin.value()
            if hasattr(self, 'ai_route_candidate_count_spin') else 8
        )
        settings = dict(
            map_width=map_width, map_height=map_height, starting_money=starting_money,
            worker_replenishment_rate=worker_replenishment_rate,
            natural_disaster_frequency=natural_disaster_frequency,
            marketplace_years_visible=marketplace_years_visible,
            line_build_speed_multiplier=line_build_speed,
            construction_cost_multiplier=construction_cost_multiplier,
            inflation_rate=inflation_rate,
            marketplace_bulk_discount_percent=bulk_discount,
            marketplace_bulk_discount_threshold=bulk_threshold,
            marketplace_railcars_per_player_factor=railcars_per_player_factor,
            ai_player_indices=ai_indices,
            ai_focus_per_player=ai_focus_per_player,
            ai_difficulty_per_player=ai_difficulty_per_player,
            ai_specialty_per_player=ai_specialty_per_player,
            ai_debug_notifications_enabled=ai_debug_notifications_enabled,
            random_ai_spawn_enabled=random_ai_spawn_enabled,
            random_ai_spawn_interval_years=random_ai_spawn_interval,
            endless_game=endless_game,
            counterfactual_population=self.counterfactual_population_checkbox.isChecked(),
            counterfactual_streets=self.counterfactual_streets_checkbox.isChecked(),
            lobby_cost=lobby_cost,
            lobby_high_chance=lobby_high_chance,
            merge_enabled=merge_enabled,
            merge_ai_ai_enabled=merge_ai_ai_enabled,
            merge_ai_human_enabled=merge_ai_human_enabled,
            merge_human_human_enabled=merge_human_human_enabled,
            ai_min_population=ai_min_population,
            ai_route_candidate_count=ai_route_candidate_count,
            merge_ai_healthy_profit_threshold_pct=self.merge_ai_healthy_threshold_spin.value() if hasattr(self, 'merge_ai_healthy_threshold_spin') else 25.0,
            merge_ai_reject_chance_pct=self.merge_ai_reject_chance_spin.value() if hasattr(self, 'merge_ai_reject_chance_spin') else 90.0,
            merge_ai_min_turns_to_live_for_accept=self.merge_ai_min_turns_to_live_spin.value() if hasattr(self, 'merge_ai_min_turns_to_live_spin') else 10,
            merge_ai_min_years_before_consider=self.merge_ai_min_years_before_consider_spin.value() if hasattr(self, 'merge_ai_min_years_before_consider_spin') else None,
            merge_ai_auto_fail_first_n_years=self.merge_ai_auto_fail_first_n_years_spin.value() if hasattr(self, 'merge_ai_auto_fail_first_n_years_spin') else None,
            war_start_chance_per_year=(self.war_start_chance_spin.value() / 100.0) if hasattr(self, 'war_start_chance_spin') else None,
            war_end_chance_per_year=(self.war_end_chance_spin.value() / 100.0) if hasattr(self, 'war_end_chance_spin') else None,
            war_worker_draft_chance_per_year=(self.war_draft_chance_spin.value() / 100.0) if hasattr(self, 'war_draft_chance_spin') else None,
            war_new_worker_cost_multiplier=self.war_worker_cost_multiplier_spin.value() if hasattr(self, 'war_worker_cost_multiplier_spin') else None,
        )
        return names, settings, bool(ai_watch_enabled)

    def GetPlayerInfoButton(self):
        self.get_player_info_button = QPushButton("Get Player Info")
        self.get_player_info_button.clicked.connect(self.on_player_info_button_clicked)
        self.info_layout.addWidget(self.get_player_info_button)

    def new_game_operations_kwargs(self, map_width: int = 100, map_height: int = 100, starting_money: int = STARTING_MONEY, worker_replenishment_rate: float = 1.0, natural_disaster_frequency: float = 1.0, marketplace_years_visible: int = None, line_build_speed_multiplier: float = None, construction_cost_multiplier: float = None, marketplace_bulk_discount_percent: float = None, marketplace_bulk_discount_threshold: int = None, marketplace_railcars_per_player_factor: float = None, ai_player_indices: list[int] = None, ai_focus_per_player: dict = None, ai_difficulty_per_player: dict = None, ai_debug_notifications_enabled: bool = True, random_ai_spawn_enabled: bool = True, random_ai_spawn_interval_years: int = 30, merge_enabled: bool = True, merge_ai_ai_enabled: bool = True, merge_ai_human_enabled: bool = True, merge_human_human_enabled: bool = True, inflation_rate: float = 1.0, default_ai_difficulty_for_spawns: str = None, ai_min_population: int = 100, ai_route_candidate_count: int = 6, merge_ai_healthy_profit_threshold_pct: float = 25.0, merge_ai_reject_chance_pct: float = 90.0, merge_ai_min_turns_to_live_for_accept: int = 10, merge_ai_min_years_before_consider: int = None, merge_ai_auto_fail_first_n_years: int = None, war_start_chance_per_year: float = None, war_end_chance_per_year: float = None, war_worker_draft_chance_per_year: float = None, war_new_worker_cost_multiplier: float = None, ai_specialty_per_player: dict = None, endless_game: bool = False, counterfactual_population: bool = True, counterfactual_streets: bool = True, lobby_cost: int = None, lobby_high_chance: float = None) -> dict:
        """Operations keyword arguments for a new game (map and ruleset come from the setup tabs)."""
        # Map selection from dynamic preset discovery (map type combo)
        combo_index = self.map_type_combo.currentIndex()
        map_preset_name = self._map_preset_names[combo_index] if combo_index < len(self._map_preset_names) else DEFAULT_PRESET_NAME
        # Reload map preset from disk only when edit mode changed population files.
        if map_preset_name and getattr(self, '_map_preset_reload_needed', False):
            try:
                from map_preset_loader import reload_map_preset_from_disk
                reload_map_preset_from_disk(map_preset_name)
            except Exception:
                pass
            self._map_preset_reload_needed = False
        default_diff = default_ai_difficulty_for_spawns
        if default_diff is None and hasattr(self, 'set_all_ai_difficulty_combo'):
            t = self.set_all_ai_difficulty_combo.currentText()
            default_diff = {'Easy': 'easy', 'Medium': 'medium', 'Hard': 'hard', 'Challenge': 'challenge'}.get(t)
        from ruleset_loader import get_active_ruleset
        ruleset_name = (
            self.game_ruleset_combo.currentText()
            if hasattr(self, 'game_ruleset_combo') and self.game_ruleset_combo.currentText()
            else get_active_ruleset()
        )
        return dict(
            map_width=map_width, map_height=map_height, starting_money=starting_money,
            worker_replenishment_rate=worker_replenishment_rate,
            natural_disaster_frequency=natural_disaster_frequency,
            ruleset_name=ruleset_name,
            map_preset_name=map_preset_name,
            marketplace_years_visible=marketplace_years_visible,
            line_build_speed_multiplier=line_build_speed_multiplier,
            construction_cost_multiplier=construction_cost_multiplier,
            marketplace_bulk_discount_percent=marketplace_bulk_discount_percent,
            marketplace_bulk_discount_threshold=marketplace_bulk_discount_threshold,
            marketplace_railcars_per_player_factor=marketplace_railcars_per_player_factor,
            ai_player_indices=ai_player_indices,
            ai_focus_per_player=ai_focus_per_player,
            ai_difficulty_per_player=ai_difficulty_per_player or {},
            random_ai_spawn_enabled=random_ai_spawn_enabled,
            random_ai_spawn_interval_years=random_ai_spawn_interval_years,
            endless_game=bool(endless_game),
            counterfactual_population=bool(counterfactual_population),
            counterfactual_streets=bool(counterfactual_streets),
            lobby_cost=lobby_cost,
            lobby_high_chance=lobby_high_chance,
            merge_enabled=merge_enabled,
            merge_ai_ai_enabled=merge_ai_ai_enabled,
            merge_ai_human_enabled=merge_ai_human_enabled,
            merge_human_human_enabled=merge_human_human_enabled,
            inflation_rate=inflation_rate,
            default_ai_difficulty_for_spawns=default_diff,
            ai_min_population=ai_min_population,
            ai_route_candidate_count=ai_route_candidate_count,
            merge_ai_healthy_profit_threshold_pct=merge_ai_healthy_profit_threshold_pct,
            merge_ai_reject_chance_pct=merge_ai_reject_chance_pct,
            merge_ai_min_turns_to_live_for_accept=merge_ai_min_turns_to_live_for_accept,
            merge_ai_min_years_before_consider=merge_ai_min_years_before_consider,
            merge_ai_auto_fail_first_n_years=merge_ai_auto_fail_first_n_years,
            war_start_chance_per_year=war_start_chance_per_year,
            war_end_chance_per_year=war_end_chance_per_year,
            war_worker_draft_chance_per_year=war_worker_draft_chance_per_year,
            war_new_worker_cost_multiplier=war_new_worker_cost_multiplier,
            ai_debug_notifications_enabled=ai_debug_notifications_enabled,
            ai_specialty_per_player=dict(ai_specialty_per_player or {}),
        )

    def start_game_with_players(self, player_names: list[str], ai_watch_enabled: bool = False, **settings):
        from operations import set_street_rules_checked_by_server
        set_street_rules_checked_by_server(False)   # (a local game checks its own routes)
        ops_kwargs = self.new_game_operations_kwargs(**settings)
        # Road/AI caches are warmed by the background AI thread, not while the window waits.
        self.operations = Operations(player_names, defer_cache_warming=True, **ops_kwargs)
        inflation_rate = ops_kwargs['inflation_rate']
        from inflation_utils import set_inflation_rate_multiplier
        set_inflation_rate_multiplier(inflation_rate)
        self.ai_watch_enabled = ai_watch_enabled
        
        if self.status_bar is None:
            self._attach_game_status_bar(self.centralWidget().layout())
        self.save_game_action.setEnabled(True)
        self.advance_year_action.setEnabled(True)
        self.refresh_displays_action.setEnabled(True)
        if hasattr(self, 'game_settings_action'):
            self.game_settings_action.setEnabled(True)
        if hasattr(self, 'propose_merge_action'):
            self._update_propose_merge_action()
        
        title = "Start Game"
        players_str = ", ".join([self.operations.get_player_name(player) for player in self.operations.get_players()])
        text = f"The game has started. The players are:\n{players_str}"
        QMessageBox.information(self, title, text)
        try:
            self.tabs.removeTab(0)
        except Exception:
            pass
        self._setup_game_tabs(initial_player_index=0)
        self.add_message(f"Game started. Players: {players_str}.")
        picked = [self._prompt_starting_vehicles(_p) for _p in self.operations.get_players()
                  if not getattr(_p, 'is_ai', False)]
        if any(picked):
            self.refresh_all_displays()
        QTimer.singleShot(100, self._start_background_ai_in_year_turns)
        QTimer.singleShot(150, self._maybe_auto_advance_year_if_ai)

    def _prompt_starting_vehicles(self, player):
        """Before play starts, ``player`` picks its starting vehicles from the first year's list
        (the choose_starting_vehicles move). Cancel keeps the default starting trains. True when
        the player picked."""
        ops = self.operations
        try:
            if ops is None or not ops.starting_vehicles_choosable(player):
                return False
            options = ops.starting_vehicle_options()
        except Exception:
            return False
        if not options:
            return False
        from PyQt6.QtWidgets import QDialogButtonBox
        from game_presets import STARTING_TRAINSETS
        dialog = QDialog(self)
        dialog.setWindowTitle(f"Starting vehicles: {ops.get_player_name(player)}")
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel(
            f"{ops.get_player_name(player)}, pick your {int(STARTING_TRAINSETS)} starting vehicles.\n"
            "Trains run on rail lines, buses on bus lines and ferries on ferry lines."))
        boxes = []
        default = next((i for i, o in enumerate(options) if o['kind'] == 'trainset' and o.get('pulls_cars')), 0)
        for n in range(int(STARTING_TRAINSETS)):
            box = QComboBox(dialog)
            for option in options:
                box.addItem(option['text'], option['key'])
            box.setCurrentIndex(default)
            layout.addWidget(QLabel(f"Vehicle {n + 1}:"))
            layout.addWidget(box)
            boxes.append(box)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            self.add_message(f"{ops.get_player_name(player)} keeps the default starting trains.")
            return False
        choices = [box.currentData() for box in boxes]
        try:
            result = ops.submit_move(player, 'choose_starting_vehicles', choices=choices)
            message = result.get('message') if isinstance(result, dict) else None
            self.add_message(f"{ops.get_player_name(player)}: {message or 'starting vehicles picked'}.")
            self._refresh_assets_now('DisplayRollingStockInfo', player)   # (made before the choice)
            return True
        except Exception as exc:
            QMessageBox.warning(self, "Starting vehicles", str(exc))
            return False

    def _is_current_player_ai(self) -> bool:
        """True if current player is AI and not eliminated."""
        if not self.operations:
            return False
        cp = self.operations.get_current_player(self.current_player_index)
        return cp is not None and getattr(cp, 'is_ai', False) and not self.operations.is_player_eliminated(cp)

    def _maybe_auto_advance_year_if_ai(self):
        """All-AI games: run in-year turns in background, then end the year when every AI is done."""
        if not self.operations or self.is_network_mode or getattr(self, '_advance_year_in_progress', False):
            return
        if self.operations.is_game_over():
            return
        active = self.operations.get_active_players()
        if not active:
            return
        if not self._is_current_player_ai():
            return
        self._year_end_pending = True
        if self.operations.get_ai_players_needing_in_year_turn():
            self._start_background_ai_in_year_turns()
            self._update_year_end_waiting_ui()
            return
        QTimer.singleShot(50, self._try_complete_year_end)

    def _start_background_ai_in_year_turns(self):
        """Run pending AI in-year turns in a background thread (parallel with human play)."""
        if not self.operations or self.is_network_mode:
            return
        if not self.operations.get_ai_players_needing_in_year_turn():
            return
        thread = getattr(self, '_ai_in_year_thread', None)
        if thread is not None and thread.isRunning():
            return
        self._ai_in_year_thread = AIInYearTurnsThread(self.operations, getattr(self, '_forecast_thread', None),
                                                     self._stop_best_fares())
        self._ai_in_year_thread.ai_progress.connect(self._on_ai_progress)
        self._ai_in_year_thread.player_year_completed.connect(self._on_ai_player_year_completed)
        self._ai_in_year_thread.finished_turns.connect(self._on_background_ai_in_year_turns_finished)
        self._ai_in_year_thread.start()

    def _on_ai_player_year_completed(self, player_name: str):
        """Refresh End Year ready counter as each AI finishes its in-year turn."""
        action_count = 0
        if self.operations:
            for p in self.operations.get_players():
                if p.get_name() == player_name:
                    action_count = int(getattr(p, '_ai_in_year_action_count', 0) or 0)
                    break
        if hasattr(self, 'ai_watch_text') and self.ai_watch_text:
            if action_count:
                self.ai_watch_text.append(f"{player_name}: {action_count} action(s) (in-year)")
            else:
                self.ai_watch_text.append(f"{player_name}: No actions")
        self._update_year_end_waiting_ui()
        if self.operations and self.operations.all_players_completed_year_actions():
            QTimer.singleShot(0, self._try_complete_year_end)

    def _on_background_ai_in_year_turns_finished(self, ai_results_list, ai_build_failures):
        # Every AI has finished: line pop-ups show the current figures again.
        self._line_popup_snapshot = None
        # (Shortly after: the worker thread reports itself running until its run() returns.)
        QTimer.singleShot(300, self._refresh_after_ai_turns)
        if ai_build_failures:
            self._show_ai_build_failure_popup(ai_build_failures)
        if ai_results_list and hasattr(self, 'ai_watch_text') and self.ai_watch_text:
            logged = set()
            for player, acts in ai_results_list:
                name = player.get_name()
                if name in logged:
                    continue
                logged.add(name)
                if acts:
                    self.ai_watch_text.append(f"{name}: {len(acts)} action(s) (in-year)")
                else:
                    self.ai_watch_text.append(f"{name}: No actions")
        self.refresh_all_displays()
        self._update_year_end_waiting_ui()
        QTimer.singleShot(50, self._try_complete_year_end)
        if self.operations.get_ai_players_needing_in_year_turn():
            QTimer.singleShot(50, self._start_background_ai_in_year_turns)
        else:
            QTimer.singleShot(100, self._maybe_auto_advance_year_if_ai)

    def _humans_to_mark_ready_on_end_year(self) -> list:
        """Human player(s) signaled ready by the current End Year click."""
        if not self.operations:
            return []
        if getattr(self, 'is_network_mode', False) and hasattr(self, 'assigned_player_id'):
            players = self.operations.get_players()
            if 0 <= self.assigned_player_id < len(players):
                p = players[self.assigned_player_id]
                if not getattr(p, 'is_ai', False) and not self.operations.is_player_eliminated(p):
                    return [p]
            return []
        cp = self.operations.get_current_player(self.current_player_index)
        if cp and not getattr(cp, 'is_ai', False) and not self.operations.is_player_eliminated(cp):
            return [cp]
        return []

    def _update_year_end_waiting_ui(self):
        """Status while End Year is requested but not all players have finished."""
        if not self.operations:
            return
        active = self.operations.get_active_players()
        done = sum(1 for p in active if self.operations.player_year_actions_completed(p))
        total = len(active)
        pending_ai = len(self.operations.get_ai_players_needing_in_year_turn())
        waiting_humans = [
            p.get_name() for p in active
            if not getattr(p, 'is_ai', False) and not self.operations.human_ready_for_year_end(p)
        ]
        if getattr(self, '_year_end_pending', False) and done < total:
            parts = [f"Ending year ({done}/{total} ready)"]
            if pending_ai:
                parts.append(f"{pending_ai} AI(s) still playing")
            if waiting_humans:
                parts.append(f"waiting: {', '.join(waiting_humans)}")
            text = " — ".join(parts)
            if self.status_end_year_timer_label:
                self.status_end_year_timer_label.setVisible(True)
                self.status_end_year_timer_label.setText(text)
        elif self.status_end_year_timer_label and not getattr(self, '_advance_year_in_progress', False):
            self.status_end_year_timer_label.setVisible(False)
            self.status_end_year_timer_label.setText("")
        self._update_end_year_button_state()
        if (
            getattr(self, '_year_end_pending', False)
            and done == total
            and total > 0
            and not getattr(self, '_advance_year_in_progress', False)
        ):
            QTimer.singleShot(0, self._try_complete_year_end)

    def _announce_winner_if_any(self) -> None:
        """Once one company is the last left standing, say so (once) and stop the years."""
        if not self.operations or not hasattr(self.operations, 'check_last_survivor_winner'):
            return
        winner = self.operations.check_last_survivor_winner()
        if winner is None or getattr(self, '_winner_announced', False):
            return
        self._winner_announced = True
        name = self.operations.get_player_name(winner)
        if getattr(self.operations.game, 'ended_at_end_year', False):
            standings = sorted(self.operations.get_active_players(),
                               key=lambda p: int(self.operations.game.company_wealth(p)), reverse=True)
            lines = "\n".join(f"{i + 1}. {self.operations.get_player_name(p)}: "
                              f"${fmt_money(self.operations.game.company_wealth(p))}"
                              for i, p in enumerate(standings))
            self.add_message(f"The last year is over. {name} wins with the most wealth.")
            self._show_end_of_game_popup(
                "The Game Is Over",
                f"The game's last year ({self.operations.get_timeline_end_year()}) is over.\n\n"
                f"{name} wins with the most wealth (cash less loans owed):\n\n{lines}\n\n"
                f"(To play on past the last year, start a game with \"No end year\" ticked.)",
            )
            self._update_end_year_button_state()
            return
        self.add_message(f"{name} wins: the last company standing.")
        self._show_end_of_game_popup(
            "We Have a Winner",
            f"{name} is the last company still in business and wins the game.\n\n"
            f"Every rival has gone bankrupt. The game is over.",
        )
        self._update_end_year_button_state()

    def _update_end_year_button_state(self):
        enabled = not getattr(self, '_advance_year_in_progress', False) and not any(
            self.operations and self.operations.human_ready_for_year_end(p)
            for p in self._humans_to_mark_ready_on_end_year()
        )
        if self.operations and getattr(self.operations, 'is_game_over', None) and self.operations.is_game_over():
            enabled = False  # someone has won
        watcher_ends = self._is_spectating() and self._watchers_end_the_year()
        if watcher_ends and getattr(self, '_watcher_end_year_year', None) == self.operations.get_year():
            enabled = False  # (asked already: waiting for the server's year end)
        spectating = self._is_spectating() and not watcher_ends
        if spectating:
            enabled = False  # out of the game: the remaining companies end the year
        if self.status_end_year_btn:
            self.status_end_year_btn.setToolTip(self.SPECTATOR_MESSAGE if spectating else "")
        if getattr(self, 'advance_year_action', None) is not None and self.operations:
            self.advance_year_action.setEnabled(enabled)
        if self.status_end_year_btn:
            self.status_end_year_btn.setEnabled(enabled)
        if (
            enabled and getattr(self, 'is_network_mode', False)
            and self.status_end_year_timer_label and not getattr(self, '_advance_year_in_progress', False)
        ):
            self.status_end_year_timer_label.setVisible(False)
            self.status_end_year_timer_label.setText("")

    def _request_year_end(self):
        """Register End Year for the active human and wait until every player has finished."""
        for player in self._humans_to_mark_ready_on_end_year():
            self.operations.mark_human_ready_for_year_end(player)
        self._year_end_pending = True
        self._update_year_end_waiting_ui()
        self._start_background_ai_in_year_turns()
        self._try_complete_year_end()

    def _all_active_players_are_ai(self) -> bool:
        if not self.operations:
            return False
        active = self.operations.get_active_players()
        return bool(active) and all(getattr(p, 'is_ai', False) for p in active)

    def _try_complete_year_end(self):
        """Run advance_year_complete once every active player has finished the year."""
        if not self.operations or getattr(self, '_advance_year_in_progress', False):
            return
        if self.operations.is_game_over():
            return   # (someone has won, or the last year is over)
        if not self.operations.all_players_completed_year_actions():
            return
        if self._all_active_players_are_ai():
            self._year_end_pending = True
        if not getattr(self, '_year_end_pending', False):
            return
        pending_ai = self.operations.get_ai_players_needing_in_year_turn()
        ai_thread = getattr(self, '_ai_in_year_thread', None)
        if pending_ai and ai_thread is not None and ai_thread.isRunning():
            return
        self._launch_advance_year_thread()

    def start_networked_game(self, game, assigned_player_id: int, network_client, network_thread, network_session_id: str, all_players_info: list, ai_watch_enabled: bool = False, rejoined: bool = False):
        """Start game UI with server-provided game state. Used when joining/creating a networked game."""
        while self.tabs.count() > 0:
            self.tabs.removeTab(0)
        self.is_network_mode = True
        # This window's copy of the street data may differ from the server's: the server judges
        # which routes follow the streets (it still checks every one it is sent).
        from operations import set_street_rules_checked_by_server
        set_street_rules_checked_by_server(True)
        self.ai_watch_enabled = bool(ai_watch_enabled)
        self.network_client = network_client
        self.network_thread = network_thread
        self.network_session_id = network_session_id
        self.assigned_player_id = assigned_player_id
        self.current_player_index = assigned_player_id
        player_names = [p.get_name() for p in game.get_players()]
        game_map = game.get_map()
        map_width = game_map.width if hasattr(game_map, 'width') else 100
        map_height = game_map.height if hasattr(game_map, 'height') else 75
        map_preset_name = getattr(game_map, 'map_preset_name', None)
        use_osm = getattr(game_map, 'use_osm', False)
        map_center_lat = getattr(game_map, 'map_center_lat', None)
        map_center_lon = getattr(game_map, 'map_center_lon', None)
        self.operations = Operations(player_names, map_width, map_height, 20000, 1.0,
                                     use_osm=use_osm, map_center_lat=map_center_lat,
                                     map_center_lon=map_center_lon, map_preset_name=map_preset_name)
        self.operations.game = game
        if network_client:
            from network_rpc import install_network_operations
            # Connected to a server: the server does all of the game's work (moves, costs,
            # elevation, snapping, forecasts); this window only shows the server's game.
            can_ask = callable(getattr(network_client, 'can_ask', None)) and network_client.can_ask()
            install_network_operations(
                self.operations,
                lambda message: network_client.send_action('operations_call', message),
                ask=self._ask_server if can_ask else None,
                adopt_state=self._adopt_answer_state if can_ask else None,
            )
            network_client.game_state_received.connect(self._on_network_game_state_received)
            network_client.error_received.connect(self._on_network_error)
            network_client.player_joined.connect(self._on_network_player_joined)
            if hasattr(network_client, 'player_left'):
                network_client.player_left.connect(self._on_network_player_left)
            if hasattr(network_client, 'year_advanced'):
                network_client.year_advanced.connect(self._on_network_year_advanced)
            if hasattr(network_client, 'end_year_status'):
                network_client.end_year_status.connect(self._on_network_end_year_status)
            if hasattr(network_client, 'chat_received'):
                network_client.chat_received.connect(lambda d: self.add_message(f"{d.get('sender', '?')}: {d.get('message', '')}"))
            # A dropped connection reconnects by itself and the server gives this player their
            # company back (it sends game_created again).
            network_client.disconnected.connect(self._on_network_connection_lost)
            network_client.game_created.connect(self._on_network_rejoined)
        self._setup_game_tabs(initial_player_index=assigned_player_id)
        if all_players_info:
            players_list = "\n".join([f"  - {p['player_name']} (Player {p['player_id'] + 1})" for p in all_players_info])
            player_name = game.get_players()[assigned_player_id].get_name()
            if rejoined:
                QMessageBox.information(self, "Rejoined Game",
                    f"Welcome back! You are again in control of {player_name}.\n\n"
                    f"Session ID: {network_session_id}\n\n"
                    f"Connected Players:\n{players_list}")
            else:
                QMessageBox.information(self, "Network Game Started",
                    f"Welcome {player_name}!\n\n"
                    f"Session ID: {network_session_id}\n\n"
                    f"Connected Players:\n{players_list}\n\n"
                    f"You are controlling: {player_name}")
        if not rejoined and 0 <= assigned_player_id < len(game.get_players()):
            self._prompt_starting_vehicles(game.get_players()[assigned_player_id])

    def _on_network_connection_lost(self):
        """The connection dropped; the client keeps reconnecting and the server keeps our seat."""
        if not getattr(self, 'is_network_mode', False) or self.network_client is None:
            return
        self.add_message("Connection to the server lost. Reconnecting...")
        if self.status_end_year_btn is not None:
            self.status_end_year_btn.setEnabled(False)

    def _on_network_rejoined(self, data):
        """The server put us back in our game after a reconnect: take its current state."""
        if data.get('session_id') != self.network_session_id or self.operations is None:
            return
        if data.get('player_id') != self.assigned_player_id:
            self.add_message("Reconnected, but the server gave this window a different company; "
                             "restart the game window to play it.")
            return
        game = self.network_client.deserialize_game_state(data.get('game_state') or {})
        if game is None:
            return
        self._adopt_network_game(game)
        self._sync_missing_competitor_tabs_from_operations()
        self.refresh_all_displays()
        self._update_end_year_button_state()
        name = game.get_players()[self.assigned_player_id].get_name()
        self.add_message(f"Reconnected to the server. You are still playing {name}.")

    def _on_network_game_state_received(self, data):
        """Handle game state update from server. While an action this client sent is still
        unanswered, a broadcast made before it would undo it on screen: it is held, and the
        newest held one is adopted once the answer arrives."""
        action_result = data.get('action_result', {}) or {}
        # The server's AIs play during the year: their moves come with the state (shown even when
        # the state itself is held back below).
        self._show_network_ai_moves(data)
        client = self.network_client
        if client is not None and hasattr(client, 'note_action_answered'):
            client.note_action_answered(action_result)
            if client.has_unanswered_actions():
                self._held_network_state = data
                return
        self._held_network_state = None
        game_state = data.get('game_state', {})
        game = self.network_client.deserialize_game_state(game_state)
        if game is not None and self.operations:
            self._adopt_network_game(game)
            if self.status_year_label:
                try:
                    self.status_year_label.setText(f"Year: {game.get_year()}")
                except Exception:
                    pass
            if action_result.get('success') and action_result.get('message'):
                self.add_message(action_result['message'])
            self._sync_missing_competitor_tabs_from_operations()
            self.refresh_all_displays()
            self._update_end_year_button_state()
            if data.get('ai_actions') or data.get('ai_turn_done'):
                self._schedule_ai_map_refresh()

    def _show_network_ai_moves(self, data):
        """AI moves the server sent while the AIs play their turns: into the AI Watch tab, and a
        message when an AI has finished its turn."""
        actions = data.get('ai_actions') or []
        failures = data.get('ai_failures') or []
        done = data.get('ai_turn_done')
        if not (actions or failures or done):
            return
        watch = getattr(self, 'ai_watch_text', None)
        if watch:
            for name, description in actions:
                watch.append(f"{name}: {description}")
            for name, reason in failures:
                watch.append(f"{name}: problem - {reason}")
        if done:
            self.add_message(f"{done} has played its turn for {data.get('ai_year', '')}.".replace(' for .', '.'))

    def _ask_server(self, action_type: str, message: dict) -> dict:
        """Send a move or calculation to the server and wait for its answer (a wait cursor
        meanwhile)."""
        from PyQt6.QtGui import QCursor
        QApplication.setOverrideCursor(QCursor(Qt.CursorShape.WaitCursor))
        try:
            return self.network_client.ask(action_type, message)
        finally:
            QApplication.restoreOverrideCursor()

    def _adopt_answer_state(self, game_state) -> None:
        """The state the server sent with its answer to this window's move: the game now (the
        displays are refreshed when the same state arrives as a broadcast, after the move)."""
        game = self.network_client.deserialize_game_state(game_state)
        if game is not None and self.operations is not None:
            self._adopt_network_game(game)

    def _adopt_network_game(self, game):
        """Make the server's latest game (and the Operations state sent with it) this client's game."""
        self.operations.game = game
        # Sync session-deleted points to new map so removed points stay removed
        game_map = game.get_map()
        deleted = getattr(self.operations, '_session_deleted_population_points', None)
        if game_map and deleted:
            if not hasattr(game_map, '_deleted_population_points'):
                game_map._deleted_population_points = set()
            game_map._deleted_population_points |= deleted
            if getattr(game_map, 'population', None) is not None:
                for pt in deleted:
                    game_map.population.pop(pt, None)

    def _on_network_error(self, message):
        """Handle network error."""
        QMessageBox.warning(self, "Network Error", message)

    def _on_network_player_joined(self, data):
        """Handle player joining (or coming back to their company)."""
        player_name = data.get('player_name')
        if data.get('rejoined'):
            self.add_message(f"{player_name} rejoined the game.")
            return
        QMessageBox.information(self, "Player Joined", f"{player_name} joined the game.")

    def _on_network_player_left(self, data):
        """Handle player leaving."""
        player_name = data.get('player_name')
        QMessageBox.information(self, "Player Left", f"{player_name} left the game.")

    def _on_network_year_advanced(self, data):
        """Handle year advanced notification."""
        new_year = data.get('new_year', 0)
        message = data.get('message', f'Year advanced to {new_year}')
        game_state_data = data.get('game_state')
        year_end_result = None
        if game_state_data and self.network_client:
            game = self.network_client.deserialize_game_state(game_state_data)
            if game is not None and self.operations:
                from network_rpc import year_end_result_of
                year_end_result = year_end_result_of(game)
                self._adopt_network_game(game)
        if self.operations:
            current_year = self.operations.get_year()
            if self.status_year_label:
                self.status_year_label.setText(f"Year: {current_year}")
        self._show_network_ai_report(data, new_year)
        self._update_end_year_button_state()
        if year_end_result:
            # The same year-end summary, events and messages as a local game.
            with self._year_end_messages():
                self._apply_advance_year_result(year_end_result, [])
        else:
            self._sync_missing_competitor_tabs_from_operations()
            self.refresh_all_displays()
            with self._year_end_messages():
                QMessageBox.information(self, "Year Advanced", message)

    def _show_network_ai_report(self, data, year):
        """The server runs the AIs: put the AI actions and money log it sent into the AI Watch tab."""
        if not (getattr(self, 'ai_watch_text', None) and self.ai_watch_text):
            return
        # (The moves the AIs made during the year were shown as they came: only the year end's.)
        shown = int(data.get('ai_actions_shown_live') or 0)
        actions = (data.get('ai_actions') or [])[shown:]
        failures = (data.get('ai_failures') or [])[int(data.get('ai_failures_shown_live') or 0):]
        if not actions and not failures:
            return
        self.ai_watch_text.append(f"End of year {year - 1} - AI actions:")
        for name, description in actions:
            self.ai_watch_text.append(f"{name}: {description}")
        for name, reason in failures:
            self.ai_watch_text.append(f"{name}: problem - {reason}")

    def _on_network_end_year_status(self, data):
        """Handle end year status update."""
        ready_count = data.get('ready_count', 0)
        total_count = data.get('total_count', 1)
        ready_players = data.get('ready_players', [])
        if self.status_year_label and self.operations:
            current_year = self.operations.get_year()
            if ready_count < total_count:
                status_text = f"Year: {current_year} ({ready_count}/{total_count} ready to end year)"
            else:
                status_text = f"Year: {current_year}"
            self.status_year_label.setText(status_text)
        if ready_count < total_count:
            status_msg = f"Waiting for other players to end year ({ready_count}/{total_count} ready: {', '.join(ready_players)})"
            if self.statusBar():
                self.statusBar().showMessage(status_msg, 3000)

    SPECTATOR_MESSAGE = "Your company is out of the game: you can watch, but not act."

    def _is_spectating(self) -> bool:
        """True when this window has no living company to play: a network client whose company
        has lost, or a local game whose human players have all lost."""
        ops = getattr(self, 'operations', None)
        if ops is None:
            return False
        try:
            players = list(ops.get_players())
            if getattr(self, 'is_network_mode', False) and hasattr(self, 'assigned_player_id'):
                pid = self.assigned_player_id
                return 0 <= pid < len(players) and ops.is_player_eliminated(players[pid])
            humans = [p for p in players if not getattr(p, 'is_ai', False)]
            # (An all-AI game has nobody who lost: whoever watches it may still adjust it.)
            return bool(humans) and all(ops.is_player_eliminated(p) for p in humans)
        except Exception:
            return False

    def _watchers_end_the_year(self) -> bool:
        """True in a network game where no human company is left playing (only AI companies):
        then whoever watches ends each year (the server allows it), or the game would stop."""
        ops = getattr(self, 'operations', None)
        if ops is None or not getattr(self, 'is_network_mode', False):
            return False
        try:
            return not any(not getattr(p, 'is_ai', False) and not ops.is_player_eliminated(p)
                           for p in ops.get_players())
        except Exception:
            return False

    def _spectator_block_reason(self, args, kwargs):
        """Why a game-changing call from this window is refused (None when allowed)."""
        if self._is_spectating():
            return self.SPECTATOR_MESSAGE
        from network_rpc import lines_in_call, players_in_call
        acting = players_in_call(args, kwargs)
        if acting:
            if getattr(acting[0], 'is_eliminated', False):
                return f"{acting[0].get_name()} is out of the game and can no longer act."
            return None
        for line in lines_in_call(args, kwargs):
            owner = getattr(line, 'owner', None)
            if owner is not None and getattr(owner, 'is_eliminated', False):
                return f"{line.name} belongs to a company that is out of the game."
        return None

    def _install_spectator_gate(self, operations) -> None:
        """Companies that have lost (humans included) keep watching but cannot change the game:
        every game-changing Operations call made from this window (the UI thread, outside the
        year end) is refused for them. AI turns and the year end run on worker threads and are
        not affected."""
        import threading
        from network_rpc import NETWORK_OPERATIONS
        if operations is None or getattr(operations, '_spectator_gate_installed', False):
            return
        window = self

        def gate(name, method):
            def call(*args, **kwargs):
                if (threading.current_thread() is threading.main_thread()
                        and not getattr(window, '_advance_year_in_progress', False)):
                    reason = window._spectator_block_reason(args, kwargs)
                    if reason:
                        raise ValueError(reason)
                return method(*args, **kwargs)
            call.__name__ = name
            call.__wrapped__ = method
            return call

        for name in NETWORK_OPERATIONS:
            method = getattr(operations, name, None)
            if callable(method):
                setattr(operations, name, gate(name, method))
        operations._spectator_gate_installed = True

    def _setup_game_tabs(self, initial_player_index: int = 0):
        """Shared setup for game tabs - used by both local and networked play."""
        self._install_spectator_gate(self.operations)
        players = self.operations.get_players()
        self.current_player_index = initial_player_index
        self._game_messages = []
        self._message_widgets = []
        # Always ensure status_messages_list is in _message_widgets when it exists
        if hasattr(self, 'status_messages_list') and self.status_messages_list is not None:
            self._message_widgets.append(self.status_messages_list)
        if self.status_bar is None:
            self._attach_game_status_bar(self.centralWidget().layout())
            self.save_game_action.setEnabled(True)
            self.advance_year_action.setEnabled(True)
            self.refresh_displays_action.setEnabled(True)
            if hasattr(self, 'game_settings_action'):
                self.game_settings_action.setEnabled(True)
        # Clear stale refs before creating new tabs to avoid deleted layout errors
        self.player_tabs_dict = {}
        self._player_tabs_keepalive = []
        # Our player: assigned in network mode, first in local mode
        our_player_id = initial_player_index if initial_player_index < len(players) else self.operations.get_player_id(players[0])
        other_player_ids = [self.operations.get_player_id(p) for p in players if self.operations.get_player_id(p) != our_player_id]
        self._our_player_id = our_player_id
        self._other_player_ids = other_player_ids
        self._all_player_indices = [our_player_id] + other_player_ids  # our first, then others
        # Tab 0: Our Player (full tabs)
        our_player = next((p for p in players if self.operations.get_player_id(p) == our_player_id), players[0])
        our_player_tabs = self._create_player_tabs(our_player, for_other_player=False)
        our_tab_idx = self.tabs.addTab(our_player_tabs, our_player.get_name())
        self.tabs.setTabIcon(our_tab_idx, player_color_icon(self.operations.get_player_color_index(our_player)))
        # Tab 1: Other Players (parent with read-only subtabs)
        if other_player_ids:
            other_container = QTabWidget()
            for pid in other_player_ids:
                other_player = next((p for p in players if self.operations.get_player_id(p) == pid), None)
                # (Companies that have gone bankrupt get no tab: e.g. in a loaded game.)
                if other_player and not self.operations.is_player_eliminated(other_player):
                    other_tabs = self._create_player_tabs(other_player, for_other_player=True)
                    sub_idx = other_container.addTab(other_tabs, other_player.get_name())
                    other_container.setTabIcon(sub_idx, player_color_icon(self.operations.get_player_color_index(other_player)))
            if other_container.count():
                self._other_players_container = other_container
                self.tabs.addTab(other_container, "Other Players")
            else:
                self._other_players_container = None
        else:
            self._other_players_container = None
        if getattr(self, 'ai_watch_enabled', False) and any(getattr(p, 'is_ai', False) for p in players):
            self._create_ai_watch_tab()
        self._create_news_log_tab()
        self._create_rules_tab()
        self._create_vehicles_tab()
        if players:
            ref_player = our_player
            ref_id = our_player_id
            self.assets_tab = self.player_tabs_dict[ref_id]['assets_tab']
            self.assets_subtabs = self.player_tabs_dict[ref_id]['assets_subtabs']
            self.lines_tab = self.player_tabs_dict[ref_id]['lines_tab']
            self.lines_layout = self.player_tabs_dict[ref_id]['lines_layout']
            self.rolling_stock_tab = self.player_tabs_dict[ref_id]['rolling_stock_tab']
            self.rolling_stock_tabs = self.player_tabs_dict[ref_id]['rolling_stock_tabs']
            self.rolling_stock_trainsets_tab = self.player_tabs_dict[ref_id]['rolling_stock_trainsets_tab']
            self.rolling_stock_trainsets_layout = self.player_tabs_dict[ref_id]['rolling_stock_trainsets_layout']
            self.rolling_stock_locomotives_tab = self.player_tabs_dict[ref_id]['rolling_stock_locomotives_tab']
            self.rolling_stock_locomotives_layout = self.player_tabs_dict[ref_id]['rolling_stock_locomotives_layout']
            self.rolling_stock_railcars_tab = self.player_tabs_dict[ref_id]['rolling_stock_railcars_tab']
            self.rolling_stock_railcars_layout = self.player_tabs_dict[ref_id]['rolling_stock_railcars_layout']
            self.workers_tab = self.player_tabs_dict[ref_id]['workers_tab']
            self.workers_layout = self.player_tabs_dict[ref_id]['workers_layout']
            self.law_tab = self.player_tabs_dict[ref_id]['law_tab']
            self.law_layout = self.player_tabs_dict[ref_id]['law_layout']
            self.government_tab = self.player_tabs_dict[ref_id]['government_tab']
            self.government_layout = self.player_tabs_dict[ref_id]['government_layout']
        # (other players' controls are hidden once, at the end)
        self._strip_controls_batch = getattr(self, '_strip_controls_batch', 0) + 1
        try:
            for player in players:
                self._refresh_assets_now('DisplayRollingStockInfo', player)
            self.DisplayMarketplaceInfo()
            self.DisplayMapInfo()
            for player in players:
                self._refresh_assets_now('DisplayLinesControls', player)
                self._refresh_assets_now('DisplayWorkersControls', player)
                self.DisplayGovernmentInfo(player)
                try:
                    self.DisplayLawInfo(player)
                except Exception as e:
                    player_id = self.operations.get_player_id(player)
                    if player_id in self.player_tabs_dict:
                        law_layout = self.player_tabs_dict[player_id].get('law_layout')
                        if law_layout:
                            law_layout.addWidget(QLabel(f"Error loading lawsuit info: {str(e)}"))
            self.refresh_construction_tab()
        finally:
            self._strip_controls_batch -= 1
        if not self._strip_controls_batch:
            self._strip_other_player_controls()
        self.update_status_bar()
        # Set initial tab: our player is always tab 0
        self.tabs.setCurrentIndex(0)

        try:
            self.tabs.currentChanged.disconnect()
        except TypeError:
            pass
        self.tabs.currentChanged.connect(self._on_game_session_main_tab_changed)
        self.tabs.currentChanged.connect(self._on_main_tab_shown_for_layout)
        self.tabs.currentChanged.connect(lambda _i: QTimer.singleShot(0, self._refresh_opened_main_tab))
        self._on_main_tab_shown_for_layout(self.tabs.currentIndex())
        if self._other_players_container is not None:
            try:
                self._other_players_container.currentChanged.disconnect()
            except TypeError:
                pass
            self._other_players_container.currentChanged.connect(self._on_game_session_other_subtab_changed)
        self._apply_view_only_state()
        self._update_game_session_tab_menu_actions()
        QTimer.singleShot(100, self._start_background_ai_in_year_turns)

    def _game_session_update_refs_for_player(self, ref_id):
        if ref_id in self.player_tabs_dict:
            d = self.player_tabs_dict[ref_id]
            self.assets_tab = d.get('assets_tab')
            self.assets_subtabs = d.get('assets_subtabs')
            self.lines_tab = d.get('lines_tab')
            self.lines_layout = d.get('lines_layout')
            self.rolling_stock_tab = d.get('rolling_stock_tab')
            self.rolling_stock_tabs = d.get('rolling_stock_tabs')
            self.rolling_stock_trainsets_tab = d.get('rolling_stock_trainsets_tab')
            self.rolling_stock_trainsets_layout = d.get('rolling_stock_trainsets_layout')
            self.rolling_stock_locomotives_tab = d.get('rolling_stock_locomotives_tab')
            self.rolling_stock_locomotives_layout = d.get('rolling_stock_locomotives_layout')
            self.rolling_stock_railcars_tab = d.get('rolling_stock_railcars_tab')
            self.rolling_stock_railcars_layout = d.get('rolling_stock_railcars_layout')
            self.workers_tab = d.get('workers_tab')
            self.workers_layout = d.get('workers_layout')
            self.law_tab = d.get('law_tab')
            self.law_layout = d.get('law_layout')
            self.government_tab = d.get('government_tab')
            self.government_layout = d.get('government_layout')
        self._apply_view_only_state()

    def _on_game_session_main_tab_changed(self, idx):
        our_player_id = getattr(self, '_our_player_id', None)
        if our_player_id is None:
            return
        if idx == 0:
            self.current_player_index = our_player_id
            self._game_session_update_refs_for_player(our_player_id)
        elif idx == 1 and getattr(self, '_other_players_container', None) is not None:
            inner_idx = self._other_players_container.currentIndex()
            opids = getattr(self, '_other_player_ids', None) or []
            if inner_idx >= 0 and inner_idx < len(opids):
                self.current_player_index = opids[inner_idx]
                self._game_session_update_refs_for_player(opids[inner_idx])
        else:
            self._game_session_update_refs_for_player(our_player_id)
        self._refresh_finance_if_showing()

    def _on_game_session_other_subtab_changed(self, inner_idx):
        if self.tabs.currentIndex() != 1 or getattr(self, '_other_players_container', None) is None:
            return
        opids = getattr(self, '_other_player_ids', None) or []
        if inner_idx < 0 or inner_idx >= len(opids):
            return
        self.current_player_index = opids[inner_idx]
        self._game_session_update_refs_for_player(opids[inner_idx])
        players_live = self.operations.get_players() if self.operations else []
        other_player = next((p for p in players_live if self.operations.get_player_id(p) == opids[inner_idx]), None)
        if other_player:
            QTimer.singleShot(0, lambda pid=opids[inner_idx]: self._refresh_opened_subtab(pid))
        self._refresh_finance_if_showing()

    def _register_midgame_other_player_ui(self, new_player):
        """Add Other Players sub-tabs for a competitor created after session start (e.g. random AI spawn)."""
        if not getattr(self, 'operations', None) or not getattr(self, 'tabs', None):
            return
        our_id = getattr(self, '_our_player_id', None)
        if our_id is None or new_player is None:
            return
        new_id = self.operations.get_player_id(new_player)
        if new_id in self.player_tabs_dict or new_id == our_id:
            return
        op = list(getattr(self, '_other_player_ids', None) or [])
        if new_id not in op:
            op.append(new_id)
        self._other_player_ids = op
        api = list(getattr(self, '_all_player_indices', None) or [])
        if new_id not in api:
            api.append(new_id)
        self._all_player_indices = api
        other_tabs = self._create_player_tabs(new_player, for_other_player=True)
        container = getattr(self, '_other_players_container', None)
        if container is not None:
            sub_idx = container.addTab(other_tabs, new_player.get_name())
            container.setTabIcon(sub_idx, player_color_icon(self.operations.get_player_color_index(new_player)))
        else:
            self._other_players_container = QTabWidget()
            sub_idx = self._other_players_container.addTab(other_tabs, new_player.get_name())
            self._other_players_container.setTabIcon(sub_idx, player_color_icon(self.operations.get_player_color_index(new_player)))
            self._other_players_container.currentChanged.connect(self._on_game_session_other_subtab_changed)
            self.tabs.insertTab(1, self._other_players_container, "Other Players")
        for name in ('DisplayRollingStockInfo', 'DisplayLinesControls', 'DisplayWorkersControls'):
            self._refresh_assets_now(name, new_player)
        self.DisplayGovernmentInfo(new_player)
        try:
            self.DisplayLawInfo(new_player)
        except Exception:
            pass
        self._apply_view_only_state()

    def _remove_eliminated_competitor_tabs(self):
        """Take companies that have gone bankrupt out of the Other Players tab (the tab itself
        goes when nobody is left in it)."""
        container = getattr(self, '_other_players_container', None)
        if not getattr(self, 'operations', None) or container is None:
            return
        our_id = getattr(self, '_our_player_id', None)
        for p in self.operations.get_players():
            if not self.operations.is_player_eliminated(p):
                continue
            pid = self.operations.get_player_id(p)
            if pid == our_id:
                continue
            entry = self.player_tabs_dict.get(pid)
            if not isinstance(entry, dict) or not entry.get('for_other_player'):
                continue
            widget = entry.get('player_tabs')
            name = self.operations.get_player_name(p)
            try:
                index = container.indexOf(widget) if widget is not None else -1
                if index < 0:
                    index = next((i for i in range(container.count()) if container.tabText(i) == name), -1)
                if index >= 0:
                    page = container.widget(index)
                    container.removeTab(index)
                    if page is not None:
                        page.deleteLater()
            except RuntimeError:
                pass
            del self.player_tabs_dict[pid]
            self._other_player_ids = [i for i in (getattr(self, '_other_player_ids', None) or []) if i != pid]
        try:
            if container.count() == 0:
                index = self.tabs.indexOf(container)
                if index >= 0:
                    self.tabs.removeTab(index)
                container.deleteLater()
                self._other_players_container = None
        except RuntimeError:
            self._other_players_container = None

    def _sync_missing_competitor_tabs_from_operations(self):
        """Other Players tab kept in step with the game: bankrupt companies leave it, and every
        other competitor has a tab (new AI companies, network resync)."""
        if not getattr(self, 'operations', None) or not getattr(self, 'tabs', None):
            return
        our_id = getattr(self, '_our_player_id', None)
        if our_id is None:
            return
        self._remove_eliminated_competitor_tabs()
        for p in self.operations.get_players():
            if self.operations.is_player_eliminated(p):
                continue
            pid = self.operations.get_player_id(p)
            if pid == our_id or pid in self.player_tabs_dict:
                continue
            self._register_midgame_other_player_ui(p)

    def _update_game_session_tab_menu_actions(self):
        """Enable Game → Open News Log / Open AI Watch when those tabs exist."""
        if not hasattr(self, 'game_open_news_log_action'):
            return
        has_news = False
        has_ai_watch = False
        if getattr(self, 'tabs', None) is not None:
            for i in range(self.tabs.count()):
                try:
                    t = self.tabs.tabText(i)
                except Exception:
                    continue
                if t == "News Log":
                    has_news = True
                elif t == "AI Watch":
                    has_ai_watch = True
        self.game_open_news_log_action.setEnabled(bool(has_news))
        self.game_open_ai_watch_action.setEnabled(bool(has_ai_watch))

    def _focus_main_tab_by_title(self, title: str) -> bool:
        """Show and focus a top-level tab by title."""
        if not getattr(self, 'tabs', None):
            return False
        for i in range(self.tabs.count()):
            try:
                if self.tabs.tabText(i) != title:
                    continue
            except Exception:
                continue
            try:
                self.tabs.setTabVisible(i, True)
            except Exception:
                pass
            self.tabs.setCurrentIndex(i)
            return True
        return False

    def _open_main_tab_by_title(self, title: str):
        self._focus_main_tab_by_title(title)

    def _open_current_player_tab(self):
        """Open/focus the currently active player's top-level tab."""
        if not getattr(self, 'tabs', None):
            return
        if not getattr(self, 'operations', None):
            return
        cp = self.operations.get_current_player(self.current_player_index)
        if cp is None:
            return
        self._focus_main_tab_by_title(self.operations.get_player_name(cp))

    def _open_active_player_subtab(self, subtab_name: str):
        """Open/focus a subtab in the active player's tab container."""
        if not getattr(self, 'operations', None):
            return
        player_id = self.current_player_index
        d = self.player_tabs_dict.get(player_id, {})
        tabs = d.get('player_tabs')
        if tabs is None:
            return

        def _norm_tab_title(t: str) -> str:
            return (t or '').replace('&', '').strip()

        want = _norm_tab_title(subtab_name)
        # Lines, Workers and Rolling Stock are inside Assets in the player's own tab.
        assets, inner = d.get('assets_tab'), d.get('assets_subtabs')
        if assets is not None and inner is not None and tabs.indexOf(assets) >= 0:
            for j in range(inner.count()):
                if _norm_tab_title(inner.tabText(j)) == want:
                    inner.setCurrentIndex(j)
                    want = _norm_tab_title(tabs.tabText(tabs.indexOf(assets)))
                    break
        matched = False
        for j in range(tabs.count()):
            try:
                if _norm_tab_title(tabs.tabText(j)) != want:
                    continue
                already_open = tabs.currentIndex() == j
                tabs.setTabVisible(j, True)
                tabs.setCurrentIndex(j)
                matched = True
                if want == 'Finance' and already_open:
                    self._on_finance_tab_shown()   # (opening it again refreshes it too)
                break
            except Exception:
                continue
        # Map: fallback to index captured at creation (avoids title mismatch / visibility edge cases).
        if not matched and want == 'Map':
            mi = d.get('map_tab_index')
            if isinstance(mi, int) and 0 <= mi < tabs.count():
                try:
                    tabs.setTabVisible(mi, True)
                    tabs.setCurrentIndex(mi)
                    matched = True
                except Exception:
                    pass
        if want == 'Map' and d.get('player_root') is not None:
            matched = True  # the map is always shown in the player's own tab
        if matched and want == 'Map':
            QTimer.singleShot(50, lambda pid=player_id: self._ensure_map_web_view_ready(pid))
        # Ensure we're actually viewing the selected player's top-level tab.
        main_widget = self._player_main_tab_widget(d)
        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)
            if w is main_widget:
                self.tabs.setCurrentIndex(i)
                return
            if w is getattr(self, '_other_players_container', None):
                for inner_idx, p in enumerate(getattr(self, '_other_player_ids', [])):
                    if p == player_id:
                        self.tabs.setCurrentIndex(i)
                        try:
                            self._other_players_container.setCurrentIndex(inner_idx)
                        except Exception:
                            pass
                        return

    def _on_game_open_news_log(self):
        if self._focus_main_tab_by_title("News Log"):
            self._refresh_news_log_tab()

    def _on_game_open_ai_watch(self):
        self._focus_main_tab_by_title("AI Watch")

    def _show_in_game_settings_dialog(self):
        """Open a dialog to change runtime game settings (AI, economy, mergers, marketplace)."""
        if not self.operations:
            return
        from PyQt6.QtWidgets import QDialogButtonBox

        current = self.operations.get_runtime_game_settings()
        has_ai = any(getattr(p, 'is_ai', False) for p in self.operations.get_players())

        dlg = QDialog(self)
        dlg.setWindowTitle("Game Settings")
        dlg.setMinimumWidth(520)
        outer = QVBoxLayout(dlg)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        layout = QVBoxLayout(body)

        ai_group = QGroupBox("AI")
        ai_layout = QVBoxLayout(ai_group)
        ai_watch_cb = QCheckBox("Enable AI Watch tab")
        ai_watch_cb.setChecked(bool(getattr(self, 'ai_watch_enabled', False)))
        ai_watch_cb.setEnabled(has_ai)
        ai_watch_cb.setToolTip("Show the AI Watch tab to monitor AI actions during End Year.")
        ai_layout.addWidget(ai_watch_cb)
        ai_debug_cb = QCheckBox("AI debug notifications")
        ai_debug_cb.setChecked(bool(current.get('ai_debug_notifications_enabled', True)))
        ai_layout.addWidget(ai_debug_cb)
        random_spawn_cb = QCheckBox("Random AI spawn (new AI joins periodically)")
        random_spawn_cb.setChecked(bool(current.get('random_ai_spawn_enabled', False)))
        ai_layout.addWidget(random_spawn_cb)
        endless_cb = QCheckBox("No end year (keep playing after the last year)")
        endless_cb.setChecked(bool(current.get('endless_game', False)))
        endless_cb.setToolTip("After the last year the population, and with it the riders, falls a little every year.")
        endless_cb.setEnabled(not (self.operations and self.operations.is_game_over()))
        ai_layout.addWidget(endless_cb)
        spawn_row = QHBoxLayout()
        spawn_row.addWidget(QLabel("Spawn interval (years):"))
        spawn_interval_spin = QSpinBox()
        spawn_interval_spin.setRange(5, 200)
        spawn_interval_spin.setValue(int(current.get('random_ai_spawn_interval_years', 30)))
        spawn_row.addWidget(spawn_interval_spin)
        spawn_row.addStretch()
        ai_layout.addLayout(spawn_row)
        min_pop_row = QHBoxLayout()
        min_pop_row.addWidget(QLabel("AI minimum endpoint population:"))
        ai_min_pop_spin = QSpinBox()
        ai_min_pop_spin.setRange(0, 10000)
        ai_min_pop_spin.setGroupSeparatorShown(True)  # population shows with commas
        ai_min_pop_spin.setValue(int(current.get('ai_min_population', 100)))
        min_pop_row.addWidget(ai_min_pop_spin)
        min_pop_row.addStretch()
        ai_layout.addLayout(min_pop_row)
        route_cand_row = QHBoxLayout()
        route_cand_row.addWidget(QLabel("AI route candidate points:"))
        ai_route_cand_spin = QSpinBox()
        ai_route_cand_spin.setRange(2, 24)
        ai_route_cand_spin.setValue(int(current.get('ai_route_candidate_count', 8)))
        ai_route_cand_spin.setToolTip(
            "Random populated points sampled when the AI chooses a new route (default 8)."
        )
        route_cand_row.addWidget(ai_route_cand_spin)
        route_cand_row.addStretch()
        ai_layout.addLayout(route_cand_row)
        layout.addWidget(ai_group)

        economy_group = QGroupBox("Economy & events")
        economy_layout = QVBoxLayout(economy_group)

        def _add_double_row(parent_layout, label, value, minimum, maximum, step=0.1, decimals=2, suffix=""):
            row = QHBoxLayout()
            row.addWidget(QLabel(label))
            spin = QDoubleSpinBox()
            spin.setRange(minimum, maximum)
            spin.setSingleStep(step)
            spin.setDecimals(decimals)
            spin.setValue(float(value))
            if suffix:
                spin.setSuffix(suffix)
            row.addWidget(spin)
            row.addStretch()
            parent_layout.addLayout(row)
            return spin

        inflation_spin = _add_double_row(economy_layout, "Inflation rate:", current.get('inflation_rate', 1.0), 0.25, 3.0, 0.25)
        loan_rate_spin = _add_double_row(
            economy_layout, "Loan interest rate:", current.get('loan_base_interest_rate', 0.01) * 100.0,
            0.0, 50.0, 0.5, 1, suffix="%",
        )
        loan_rate_spin.setToolTip("Base yearly interest on new loans, for a borrower sure to repay. Each loan is priced once, when taken: the base plus up to 25% more for a risky borrower and a little for long terms, all then halved (0.5% to about 13% at the default 1%).")
        replen_spin = _add_double_row(economy_layout, "Worker replenishment:", current.get('worker_replenishment_rate', 1.0), 0.1, 5.0, 0.1, 1)
        disaster_spin = _add_double_row(economy_layout, "Disaster frequency:", current.get('natural_disaster_frequency', 1.0), 0.1, 5.0, 0.1, 1)
        build_speed_spin = _add_double_row(economy_layout, "Line build speed:", current.get('line_build_speed_multiplier', 1.0), 0.5, 5.0, 0.25, 2)
        construction_cost_spin = _add_double_row(
            economy_layout,
            "Construction cost multiplier:",
            current.get('construction_cost_multiplier', 1.0),
            0.25, 10.0, 0.25, 2,
        )
        construction_cost_spin.setToolTip(
            "Multiplier for all construction (lines, extensions, stations, upgrades, ferries)."
        )
        tax_multiplier_spin = _add_double_row(
            economy_layout, "Poll & property tax multiplier:", current.get('tax_multiplier', 3.375), 0.0, 10.0, 0.25, 2,
        )
        tax_multiplier_spin.setToolTip("The property tax is its base rates times this (the wealth and income taxes have their own rates).")
        income_fav_spin = _add_double_row(
            economy_layout, "Income tax full rate, favoured:", current.get('income_tax_full_rate_favored', 0.25) * 100.0,
            0.0, 100.0, 1.0, 1, suffix="%",
        )
        income_fav_spin.setToolTip("Full income tax rate for a company the National Congress fully favours.")
        income_unfav_spin = _add_double_row(
            economy_layout, "Income tax full rate, unfavoured:", current.get('income_tax_full_rate_unfavored', 0.40) * 100.0,
            0.0, 100.0, 1.0, 1, suffix="%",
        )
        income_unfav_spin.setToolTip("Full income tax rate for a company the National Congress fully opposes "
                                     "(in proportion between the two for everyone else).")
        layout.addWidget(economy_group)

        merge_group = QGroupBox("Mergers")
        merge_layout = QVBoxLayout(merge_group)
        merge_enabled_cb = QCheckBox("Allow mergers (master switch)")
        merge_enabled_cb.setChecked(bool(current.get('merge_enabled', False)))
        merge_layout.addWidget(merge_enabled_cb)
        merge_hh_cb = QCheckBox("Allow mergers between humans")
        merge_hh_cb.setChecked(bool(current.get('merge_human_human_enabled', True)))
        merge_layout.addWidget(merge_hh_cb)
        merge_aa_cb = QCheckBox("Allow mergers between AIs")
        merge_aa_cb.setChecked(bool(current.get('merge_ai_ai_enabled', True)))
        merge_layout.addWidget(merge_aa_cb)
        merge_ah_cb = QCheckBox("Allow mergers between humans and AIs")
        merge_ah_cb.setChecked(bool(current.get('merge_ai_human_enabled', True)))
        merge_layout.addWidget(merge_ah_cb)
        merge_healthy_spin = _add_double_row(
            merge_layout, "AI healthy profit threshold:", current.get('merge_ai_healthy_profit_threshold_pct', 25.0), 0, 100, 1, 0, "%",
        )
        merge_reject_spin = _add_double_row(
            merge_layout, "AI reject merger chance:", current.get('merge_ai_reject_chance_pct', 90.0), 0, 100, 1, 0, "%",
        )
        merge_ttl_row = QHBoxLayout()
        merge_ttl_row.addWidget(QLabel("AI auto-reject if turns to live >"))
        merge_ttl_spin = QSpinBox()
        merge_ttl_spin.setRange(0, 200)
        merge_ttl_spin.setValue(int(current.get('merge_ai_min_turns_to_live_for_accept', 10)))
        merge_ttl_row.addWidget(merge_ttl_spin)
        merge_ttl_row.addStretch()
        merge_layout.addLayout(merge_ttl_row)
        merge_years_row = QHBoxLayout()
        merge_years_row.addWidget(QLabel("AI years before considering merge:"))
        merge_years_spin = QSpinBox()
        merge_years_spin.setRange(0, 50)
        merge_years_spin.setValue(int(current.get('merge_ai_min_years_before_consider', 0)))
        merge_years_row.addWidget(merge_years_spin)
        merge_years_row.addWidget(QLabel("Auto-fail AI merges first N years:"))
        merge_fail_spin = QSpinBox()
        merge_fail_spin.setRange(0, 50)
        merge_fail_spin.setValue(int(current.get('merge_ai_auto_fail_first_n_years', 0)))
        merge_years_row.addWidget(merge_fail_spin)
        merge_years_row.addStretch()
        merge_layout.addLayout(merge_years_row)
        layout.addWidget(merge_group)

        market_group = QGroupBox("Marketplace")
        market_layout = QVBoxLayout(market_group)
        mp_years_row = QHBoxLayout()
        mp_years_row.addWidget(QLabel("Years visible:"))
        mp_years_spin = QSpinBox()
        mp_years_spin.setRange(1, 200)
        mp_years_spin.setValue(int(current.get('marketplace_years_visible', 40)))
        mp_years_row.addWidget(mp_years_spin)
        mp_years_row.addStretch()
        market_layout.addLayout(mp_years_row)
        bulk_pct_spin = _add_double_row(
            market_layout, "Bulk discount:", current.get('marketplace_bulk_discount_percent', 0.0), 0, 100, 1, 0, "%",
        )
        bulk_thr_row = QHBoxLayout()
        bulk_thr_row.addWidget(QLabel("Bulk discount threshold (items):"))
        bulk_thr_spin = QSpinBox()
        bulk_thr_spin.setRange(1, 100)
        bulk_thr_spin.setValue(int(current.get('marketplace_bulk_discount_threshold', 10)))
        bulk_thr_row.addWidget(bulk_thr_spin)
        bulk_thr_row.addStretch()
        market_layout.addLayout(bulk_thr_row)
        railcars_factor_spin = _add_double_row(
            market_layout,
            "Railcars per player factor:",
            current.get('marketplace_railcars_per_player_factor', 2.0),
            0.5, 10.0, 0.5, 1,
        )
        layout.addWidget(market_group)

        war_group = QGroupBox("War events")
        war_layout = QVBoxLayout(war_group)
        war_start_spin = QSpinBox()
        war_start_spin.setRange(0, 100)
        war_start_spin.setValue(int(round(float(current.get('war_start_chance_per_year', 0.0)) * 100)))
        war_start_row = QHBoxLayout()
        war_start_row.addWidget(QLabel("Start chance per year (%):"))
        war_start_row.addWidget(war_start_spin)
        war_start_row.addStretch()
        war_layout.addLayout(war_start_row)
        war_end_spin = QSpinBox()
        war_end_spin.setRange(0, 100)
        war_end_spin.setValue(int(round(float(current.get('war_end_chance_per_year', 0.0)) * 100)))
        war_end_row = QHBoxLayout()
        war_end_row.addWidget(QLabel("End chance per year (%):"))
        war_end_row.addWidget(war_end_spin)
        war_end_row.addStretch()
        war_layout.addLayout(war_end_row)
        war_draft_spin = QSpinBox()
        war_draft_spin.setRange(0, 100)
        war_draft_spin.setValue(int(round(float(current.get('war_worker_draft_chance_per_year', 0.0)) * 100)))
        war_draft_row = QHBoxLayout()
        war_draft_row.addWidget(QLabel("Worker draft chance per war year (%):"))
        war_draft_row.addWidget(war_draft_spin)
        war_draft_row.addStretch()
        war_layout.addLayout(war_draft_row)
        war_cost_spin = _add_double_row(
            war_layout, "New worker cost multiplier:", current.get('war_new_worker_cost_multiplier', 1.0), 1.0, 3.0, 0.05,
        )
        layout.addWidget(war_group)
        layout.addStretch()
        scroll.setWidget(body)
        outer.addWidget(scroll)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
        )
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        outer.addWidget(buttons)

        if dlg.exec() != QDialog.DialogCode.Accepted:
            return

        settings = {
            'ai_debug_notifications_enabled': ai_debug_cb.isChecked(),
            'random_ai_spawn_enabled': random_spawn_cb.isChecked(),
            'endless_game': endless_cb.isChecked(),
            'random_ai_spawn_interval_years': spawn_interval_spin.value(),
            'ai_min_population': ai_min_pop_spin.value(),
            'ai_route_candidate_count': ai_route_cand_spin.value(),
            'merge_enabled': merge_enabled_cb.isChecked(),
            'merge_human_human_enabled': merge_hh_cb.isChecked(),
            'merge_ai_ai_enabled': merge_aa_cb.isChecked(),
            'merge_ai_human_enabled': merge_ah_cb.isChecked(),
            'merge_ai_healthy_profit_threshold_pct': merge_healthy_spin.value(),
            'merge_ai_reject_chance_pct': merge_reject_spin.value(),
            'merge_ai_min_turns_to_live_for_accept': merge_ttl_spin.value(),
            'merge_ai_min_years_before_consider': merge_years_spin.value(),
            'merge_ai_auto_fail_first_n_years': merge_fail_spin.value(),
            'worker_replenishment_rate': replen_spin.value(),
            'natural_disaster_frequency': disaster_spin.value(),
            'inflation_rate': inflation_spin.value(),
            'loan_base_interest_rate': loan_rate_spin.value() / 100.0,
            'line_build_speed_multiplier': build_speed_spin.value(),
            'construction_cost_multiplier': construction_cost_spin.value(),
            'marketplace_years_visible': mp_years_spin.value(),
            'marketplace_bulk_discount_percent': bulk_pct_spin.value(),
            'marketplace_bulk_discount_threshold': bulk_thr_spin.value(),
            'marketplace_railcars_per_player_factor': railcars_factor_spin.value(),
            'war_start_chance_per_year': war_start_spin.value() / 100.0,
            'war_end_chance_per_year': war_end_spin.value() / 100.0,
            'war_worker_draft_chance_per_year': war_draft_spin.value() / 100.0,
            'war_new_worker_cost_multiplier': war_cost_spin.value(),
            'tax_multiplier': tax_multiplier_spin.value(),
            'income_tax_full_rate_favored': income_fav_spin.value() / 100.0,
            'income_tax_full_rate_unfavored': income_unfav_spin.value() / 100.0,
        }
        self.operations.apply_runtime_game_settings(settings)

        want_ai_watch = ai_watch_cb.isChecked() and has_ai
        if want_ai_watch and not getattr(self, 'ai_watch_enabled', False):
            self.ai_watch_enabled = True
            self._create_ai_watch_tab()
            self._update_game_session_tab_menu_actions()
        elif not want_ai_watch:
            self.ai_watch_enabled = False
            self._update_game_session_tab_menu_actions()

        if hasattr(self, '_update_propose_merge_action'):
            self._update_propose_merge_action()
        self.add_message("Game settings updated.")

    def _apply_view_only_state(self):
        """When viewing another player: tabs stay enabled (can switch subtabs) but contents are read-only (no buttons)."""
        for player_id, d in self.player_tabs_dict.items():
            for key in ('assets_tab', 'map_tab', 'marketplace_tab', 'construction_tab', 'law_tab', 'government_tab'):
                w = d.get(key)
                if w is not None:
                    w.setEnabled(True)


    def _create_finance_tab(self, player, refs: dict, read_only: bool = False) -> QWidget:
        """A company's Finance tab, its parts noted in ``refs`` (its player_tabs_dict).
        ``read_only`` (other players' tabs): figures and loans only, none of the controls."""
        # Finance tab: side-by-side columns (this year, next year predicted, active loans,
        # borrowing), so everything is visible at once without scrolling one long list.
        finance_tab = QWidget()
        finance_layout = QVBoxLayout()
        finance_tab.setLayout(finance_layout)
        finance_label = QLabel("Finance")
        finance_label.setStyleSheet("font-weight: bold; font-size: 14px;")
        finance_header = QHBoxLayout()
        finance_header.addWidget(finance_label)
        finance_status_label = QLabel("")
        finance_status_label.setStyleSheet("color: #666;")
        finance_header.addWidget(finance_status_label, 1)
        if not read_only:
            finance_refresh_btn = QPushButton("Refresh")
            finance_refresh_btn.setToolTip("Work this tab's forecasts out again from the game as it is now "
                                           "(they take a few seconds).")
            finance_refresh_btn.clicked.connect(lambda: self._refresh_finance_now())
            finance_header.addWidget(finance_refresh_btn)
            refs['finance_refresh_btn'] = finance_refresh_btn
        finance_layout.addLayout(finance_header)
        # Compact columns that share the pane's width and wrap onto a second row when they
        # do not fit (no horizontal scrolling).
        finance_tab.setStyleSheet("QGroupBox, QLabel, QPushButton, QSpinBox { font-size: 11px; }")
        finance_columns = _WrappingColumns(spacing=8)

        def _finance_column(title, min_width):
            group = QGroupBox(title)
            col = QVBoxLayout()
            col.setContentsMargins(6, 4, 6, 4)
            col.setSpacing(3)
            group.setLayout(col)
            finance_columns.add_column(group, min_width)
            return col

        # Last year's settled earnings and this year's expectation side by side in one table.
        earnings_layout = _finance_column("Earnings: last year and this year", 300)
        finance_this_year_layout = earnings_layout
        finance_next_year_layout = _finance_column("Next year (predicted)", 175)
        loans_list_layout = _finance_column("Active loans", 170)
        if not read_only:
            self._add_finance_controls(player, finance_columns, refs)
        finance_scroll = QScrollArea()
        finance_scroll.setWidget(finance_columns)
        finance_scroll.setWidgetResizable(True)
        finance_scroll.setFrameShape(QFrame.Shape.NoFrame)
        finance_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        finance_layout.addWidget(finance_scroll, 1)
        refs.update({
            'finance_tab': finance_tab, 'finance_status_label': finance_status_label,
            'finance_this_year_layout': finance_this_year_layout,
            'finance_next_year_layout': finance_next_year_layout,
            'earnings_layout': earnings_layout, 'loans_list_layout': loans_list_layout,
        })
        return finance_tab

    def _add_finance_controls(self, player, finance_columns, refs: dict) -> None:
        """The Finance tab's Borrow and Give money columns (the player's own tab only)."""
        borrow_group = QGroupBox("Borrow")
        loans_layout = QVBoxLayout()
        loans_layout.setContentsMargins(6, 4, 6, 4)
        loans_layout.setSpacing(3)
        borrow_group.setLayout(loans_layout)
        amount_row = QHBoxLayout()
        amount_row.addWidget(QLabel("Amount:"))
        loan_amount_spin = QSpinBox()
        loan_amount_spin.setRange(0, 0)
        loan_amount_spin.setSingleStep(1000)
        loan_amount_spin.setPrefix("$")
        loan_amount_spin.setGroupSeparatorShown(True)
        amount_row.addWidget(loan_amount_spin, 1)
        loans_layout.addLayout(amount_row)
        years_row = QHBoxLayout()
        years_row.addWidget(QLabel("Term:"))
        loan_years_spin = QSpinBox()
        from game_presets import LOAN_MAX_TERM_YEARS, LOAN_MIN_TERM_YEARS
        loan_years_spin.setRange(LOAN_MIN_TERM_YEARS, LOAN_MAX_TERM_YEARS)
        loan_years_spin.setSuffix(" years")
        loan_years_spin.setToolTip("Longer loans have smaller yearly payments but a slightly higher rate.")
        years_row.addWidget(loan_years_spin, 1)
        loans_layout.addLayout(years_row)
        take_loan_btn = QPushButton("Take Loan")
        loans_layout.addWidget(take_loan_btn)
        loan_terms_label = QLabel("")
        loan_terms_label.setWordWrap(True)
        loans_layout.addWidget(loan_terms_label)
        loans_layout.addStretch()
        finance_columns.add_column(borrow_group, 175)
        give_group = QGroupBox("Give money")
        give_layout = QVBoxLayout()
        give_layout.setContentsMargins(6, 4, 6, 4)
        give_layout.setSpacing(3)
        give_group.setLayout(give_layout)
        give_to_row = QHBoxLayout()
        give_to_row.addWidget(QLabel("To:"))
        give_recipient_combo = QComboBox()
        give_to_row.addWidget(give_recipient_combo, 1)
        give_layout.addLayout(give_to_row)
        give_amount_row = QHBoxLayout()
        give_amount_row.addWidget(QLabel("Amount:"))
        give_amount_spin = QSpinBox()
        give_amount_spin.setRange(0, 0)
        give_amount_spin.setSingleStep(1000)
        give_amount_spin.setPrefix("$")
        give_amount_spin.setGroupSeparatorShown(True)
        give_amount_row.addWidget(give_amount_spin, 1)
        give_layout.addLayout(give_amount_row)
        give_money_btn = QPushButton("Give Money")
        give_layout.addWidget(give_money_btn)
        give_layout.addStretch()
        finance_columns.add_column(give_group, 175)
        give_money_btn.clicked.connect(lambda _c=False, p=player: self._on_give_money_clicked(p))
        loan_amount_spin.valueChanged.connect(
            lambda _v, p=player: self._update_loan_terms(p))
        loan_years_spin.valueChanged.connect(
            lambda _v, p=player: self._update_loan_terms(p))
        take_loan_btn.clicked.connect(lambda _c=False, p=player: self._on_take_loan_clicked(p))
        refs.update({
            'borrow_group': borrow_group, 'loan_amount_spin': loan_amount_spin,
            'loan_years_spin': loan_years_spin, 'loan_terms_label': loan_terms_label,
            'take_loan_btn': take_loan_btn, 'give_recipient_combo': give_recipient_combo,
            'give_amount_spin': give_amount_spin, 'give_money_btn': give_money_btn,
        })

    def _create_player_tabs(self, player, for_other_player: bool = False):
        """Create player tabs. When for_other_player=True: read-only, subtabs are Lines, Workers, Rolling Stock, Finance, Construction."""
        player_id = self.operations.get_player_id(player)
        player_name = player.get_name()
        player_tabs = QTabWidget()
        player_tabs_dict = {'for_other_player': for_other_player}
        # Assets tab: Lines, Workers and Rolling Stock combined (our player) or direct tabs (other players)
        assets_tab = QWidget()
        assets_main_layout = QVBoxLayout()
        assets_tab.setLayout(assets_main_layout)
        assets_subtabs = QTabWidget()
        assets_main_layout.addWidget(assets_subtabs)
        # Lines sub-tab
        lines_tab = QWidget()
        lines_layout = QVBoxLayout()
        lines_tab.setLayout(lines_layout)
        lines_scroll, lines_scroll_layout = _make_tab_body_scroll()
        if getattr(player, 'is_ai', False):
            from ai_specialties import label as specialty_label, specialties_of
            spec_names = [specialty_label(sp) for sp in specialties_of(player)]
            spec_text = " and ".join(spec_names) + (" (taking turns)" if len(spec_names) > 1 else "")
            if spec_text:
                spec_label = QLabel(f"Specializes in: {spec_text}")
                spec_label.setToolTip(
                    "This company builds only this kind of line until it is profitable, "
                    "then also builds other kinds."
                )
                lines_layout.addWidget(spec_label)
        # The lines list (scrolls as usual) with a contents bar on the left: a button per line
        # that scrolls to its section.
        lines_body_row, lines_toc_layout = _with_contents_bar(lines_scroll, not for_other_player)
        lines_layout.addLayout(lines_body_row, 1)
        player_tabs_dict['lines_toc_layout'] = lines_toc_layout
        if not for_other_player:
            # No duplicate buttons at top (Extend Station, Assign Trainset, Unassign Trainset are in Edit Line popup)
            pass
        assets_subtabs.addTab(lines_tab, "Lines")
        # Workers sub-tab
        workers_tab = QWidget()
        workers_layout = QVBoxLayout()
        workers_tab.setLayout(workers_layout)
        self.add_year_display_to_tab(workers_layout, include_end_year_button=False)
        workers_scroll, workers_scroll_layout = _make_tab_body_scroll()
        workers_layout.addWidget(workers_scroll, 1)
        assets_subtabs.addTab(workers_tab, "Workers")
        # Rolling Stock: one page, no sub-tabs. Full trainsets first; spare locomotives and
        # railcars (not in any trainset) are listed underneath them.
        rolling_stock_tab = QWidget()
        rolling_stock_main_layout = QVBoxLayout(rolling_stock_tab)
        rolling_stock_tabs = None  # (kept for older references; there are no sub-tabs now)
        rolling_stock_scroll, rolling_stock_body_layout = _make_tab_body_scroll()
        # (its contents bar, a button per section and per model, is filled by _rebuild_rolling_stock_toc)
        rolling_stock_body_row, rolling_stock_toc_layout = _with_contents_bar(rolling_stock_scroll, not for_other_player)
        rolling_stock_main_layout.addLayout(rolling_stock_body_row, 1)
        assets_subtabs.addTab(rolling_stock_tab, "Rolling Stock")
        player_tabs_dict['rolling_stock_toc_layout'] = rolling_stock_toc_layout
        player_tabs_dict['rolling_stock_scroll'] = rolling_stock_scroll
        rolling_stock_section_headers = {}

        def _rolling_stock_section(title):
            header = QLabel(title)
            header.setStyleSheet("font-weight: bold; font-size: 13px; margin-top: 6px;")
            rolling_stock_section_headers[title] = header
            rolling_stock_body_layout.addWidget(header)
            section = QWidget()
            section_layout = QVBoxLayout()
            section_layout.setContentsMargins(0, 0, 0, 0)
            section.setLayout(section_layout)
            rolling_stock_body_layout.addWidget(section)
            return section, section_layout

        rolling_stock_trainsets_tab = QWidget()
        rolling_stock_trainsets_layout = QVBoxLayout()
        rolling_stock_trainsets_layout.setContentsMargins(0, 0, 0, 0)
        rolling_stock_trainsets_tab.setLayout(rolling_stock_trainsets_layout)
        rolling_stock_body_layout.insertWidget(0, rolling_stock_trainsets_tab)
        trainsets_header = QLabel("Trainsets")
        trainsets_header.setStyleSheet("font-weight: bold; font-size: 13px;")
        rolling_stock_trainsets_layout.addWidget(trainsets_header)
        rolling_stock_section_headers["Trainsets"] = trainsets_header
        player_tabs_dict['rolling_stock_section_headers'] = rolling_stock_section_headers
        rolling_stock_trainsets_content_layout = QVBoxLayout()
        rolling_stock_trainsets_layout.addLayout(rolling_stock_trainsets_content_layout)
        rolling_stock_locomotives_tab, rolling_stock_locomotives_layout = _rolling_stock_section(
            "Spare locomotives (not in a trainset)")
        rolling_stock_locomotives_content_layout = rolling_stock_locomotives_layout
        rolling_stock_railcars_tab, rolling_stock_railcars_layout = _rolling_stock_section(
            "Spare railcars (not in a trainset)")
        rolling_stock_railcars_content_layout = rolling_stock_railcars_layout
        rolling_stock_body_layout.addStretch()
        if for_other_player:
            # Other players: subtabs are Lines, Workers, Rolling Stock, Finance, Construction (no Assets wrapper)
            player_tabs.addTab(lines_tab, "Lines")
            player_tabs.addTab(workers_tab, "Workers")
            player_tabs.addTab(rolling_stock_tab, "Rolling Stock")
            other_finance_tab = self._create_finance_tab(player, player_tabs_dict, read_only=True)
            player_tabs.addTab(other_finance_tab, "Finance")
            player_tabs.currentChanged.connect(
                lambda i: self._on_finance_tab_shown() if player_tabs.widget(i) is other_finance_tab else None)
        else:
            player_tabs.addTab(assets_tab, "Assets")
        law_tab = None
        law_layout = None
        if not for_other_player:
            law_tab = QWidget()
            law_layout = QVBoxLayout()
            law_tab.setLayout(law_layout)
            player_tabs.addTab(law_tab, "Law")
            self.add_year_display_to_tab(law_layout, include_end_year_button=False)
            # Propose Merge (request merger with desperate AI or human) - in Law tab per user request
            propose_merge_btn = QPushButton("Propose Merge")
            propose_merge_btn.setToolTip("Propose a merger with another company (AI or human). You can propose at any time. Desperate targets will accept.")
            propose_merge_btn.clicked.connect(lambda checked=False, p=player: self._on_propose_merge_clicked(p))
            law_layout.addWidget(propose_merge_btn)
            finance_tab = self._create_finance_tab(player, player_tabs_dict)
            player_tabs.addTab(finance_tab, "Finance")
            # Chat input in Law tab (messages display in status bar box)
            chat_layout = QHBoxLayout()
            chat_input = QLineEdit()
            chat_input.setPlaceholderText("Type a message...")
            chat_input.setMaximumWidth(400)
            send_btn = QPushButton("Send")
            def on_send_chat():
                text = chat_input.text().strip()
                if text:
                    msg = f"{player_name}: {text}"
                    self.add_message(msg)
                    chat_input.clear()
            send_btn.clicked.connect(on_send_chat)
            chat_input.returnPressed.connect(on_send_chat)
            law_layout.addLayout(chat_layout)
            chat_layout.addWidget(chat_input)
            chat_layout.addWidget(send_btn)
            chat_layout.addStretch()
        marketplace_tab = QWidget()
        marketplace_main_layout = QVBoxLayout()
        marketplace_tab.setLayout(marketplace_main_layout)
        if not for_other_player:
            view_marketplace_button = QPushButton("Refresh Marketplace")
            view_marketplace_button.clicked.connect(self.view_marketplace_button_clicked)
            marketplace_main_layout.addWidget(view_marketplace_button)
        marketplace_tabs = QTabWidget()
        marketplace_main_layout.addWidget(marketplace_tabs)
        marketplace_lines_tab = QWidget()
        marketplace_lines_scroll = QScrollArea()
        marketplace_lines_scroll.setWidgetResizable(True)
        marketplace_lines_scroll.setMaximumHeight(400)
        marketplace_lines_widget = QWidget()
        marketplace_lines_layout = QVBoxLayout()
        marketplace_lines_widget.setLayout(marketplace_lines_layout)
        marketplace_lines_scroll.setWidget(marketplace_lines_widget)
        lines_tab_layout = QVBoxLayout()
        lines_tab_layout.addWidget(marketplace_lines_scroll)
        marketplace_lines_tab.setLayout(lines_tab_layout)
        marketplace_tabs.addTab(marketplace_lines_tab, "Lines")
        
        marketplace_trainsets_tab = QWidget()
        marketplace_trainsets_scroll = QScrollArea()
        marketplace_trainsets_scroll.setWidgetResizable(True)
        marketplace_trainsets_scroll.setMaximumHeight(400)
        marketplace_trainsets_widget = QWidget()
        marketplace_trainsets_layout = QVBoxLayout()
        marketplace_trainsets_widget.setLayout(marketplace_trainsets_layout)
        marketplace_trainsets_scroll.setWidget(marketplace_trainsets_widget)
        trainsets_tab_layout = QVBoxLayout()
        trainsets_tab_layout.addWidget(marketplace_trainsets_scroll)
        marketplace_trainsets_tab.setLayout(trainsets_tab_layout)
        marketplace_tabs.addTab(marketplace_trainsets_tab, "Trainsets")
        
        marketplace_locomotives_tab = QWidget()
        marketplace_locomotives_scroll = QScrollArea()
        marketplace_locomotives_scroll.setWidgetResizable(True)
        marketplace_locomotives_scroll.setMaximumHeight(400)
        marketplace_locomotives_widget = QWidget()
        marketplace_locomotives_layout = QVBoxLayout()
        marketplace_locomotives_widget.setLayout(marketplace_locomotives_layout)
        marketplace_locomotives_scroll.setWidget(marketplace_locomotives_widget)
        locomotives_tab_layout = QVBoxLayout()
        locomotives_tab_layout.addWidget(marketplace_locomotives_scroll)
        marketplace_locomotives_tab.setLayout(locomotives_tab_layout)
        marketplace_tabs.addTab(marketplace_locomotives_tab, "Locomotives")
        
        marketplace_ferries_tab = QWidget()
        marketplace_ferries_scroll = QScrollArea()
        marketplace_ferries_scroll.setWidgetResizable(True)
        marketplace_ferries_scroll.setMaximumHeight(400)
        marketplace_ferries_widget = QWidget()
        marketplace_ferries_layout = QVBoxLayout()
        marketplace_ferries_widget.setLayout(marketplace_ferries_layout)
        marketplace_ferries_scroll.setWidget(marketplace_ferries_widget)
        ferries_tab_layout = QVBoxLayout()
        ferries_tab_layout.addWidget(marketplace_ferries_scroll)
        marketplace_ferries_tab.setLayout(ferries_tab_layout)
        marketplace_tabs.addTab(marketplace_ferries_tab, "Ferries")
        
        marketplace_buses_tab = QWidget()
        marketplace_buses_scroll = QScrollArea()
        marketplace_buses_scroll.setWidgetResizable(True)
        marketplace_buses_scroll.setMaximumHeight(400)
        marketplace_buses_widget = QWidget()
        marketplace_buses_layout = QVBoxLayout()
        marketplace_buses_widget.setLayout(marketplace_buses_layout)
        marketplace_buses_scroll.setWidget(marketplace_buses_widget)
        buses_tab_layout = QVBoxLayout()
        buses_tab_layout.addWidget(marketplace_buses_scroll)
        marketplace_buses_tab.setLayout(buses_tab_layout)
        marketplace_tabs.addTab(marketplace_buses_tab, "Buses")
        
        marketplace_horses_trolleys_tab = QWidget()
        marketplace_horses_trolleys_scroll = QScrollArea()
        marketplace_horses_trolleys_scroll.setWidgetResizable(True)
        marketplace_horses_trolleys_scroll.setMaximumHeight(400)
        marketplace_horses_trolleys_widget = QWidget()
        marketplace_horses_trolleys_layout = QVBoxLayout()
        marketplace_horses_trolleys_widget.setLayout(marketplace_horses_trolleys_layout)
        marketplace_horses_trolleys_scroll.setWidget(marketplace_horses_trolleys_widget)
        horses_trolleys_tab_layout = QVBoxLayout()
        horses_trolleys_tab_layout.addWidget(marketplace_horses_trolleys_scroll)
        marketplace_horses_trolleys_tab.setLayout(horses_trolleys_tab_layout)
        marketplace_tabs.addTab(marketplace_horses_trolleys_tab, "Horses & Trolleys")
        
        marketplace_railcars_tab = QWidget()
        marketplace_railcars_scroll = QScrollArea()
        marketplace_railcars_scroll.setWidgetResizable(True)
        marketplace_railcars_scroll.setMaximumHeight(400)
        marketplace_railcars_widget = QWidget()
        marketplace_railcars_layout = QVBoxLayout()
        marketplace_railcars_widget.setLayout(marketplace_railcars_layout)
        marketplace_railcars_scroll.setWidget(marketplace_railcars_widget)
        railcars_tab_layout = QVBoxLayout()
        railcars_tab_layout.addWidget(marketplace_railcars_scroll)
        marketplace_railcars_tab.setLayout(railcars_tab_layout)
        marketplace_tabs.addTab(marketplace_railcars_tab, "Railcars")
        marketplace_resources_tab = QWidget()
        marketplace_resources_layout = QVBoxLayout()
        marketplace_resources_tab.setLayout(marketplace_resources_layout)
        marketplace_tabs.addTab(marketplace_resources_tab, "Resources")
        # (No Marketplace tab: the Assets sections open it in a pop-up window, see
        # _open_marketplace_popup.)
        if not for_other_player:
            lines_market_btn = QPushButton("Buy Lines from the Marketplace…")
            lines_market_btn.setToolTip("Lines other companies have put up for sale.")
            lines_market_btn.clicked.connect(lambda _=False, pid=player_id: self._open_marketplace_popup(pid, 'lines'))
            stock_market_btn = QPushButton("Buy Rolling Stock from the Marketplace…")
            stock_market_btn.setToolTip("Trainsets, locomotives, railcars, ferries, horse cars and trolleys, buses, and resources.")
            stock_market_btn.clicked.connect(lambda _=False, pid=player_id: self._open_marketplace_popup(pid, 'rolling_stock'))
            lines_layout.insertWidget(0, lines_market_btn)
            rolling_stock_main_layout.insertWidget(0, stock_market_btn)
        map_tab = QWidget()
        # Create main horizontal layout: sidebar on left, map on right
        map_main_layout = QHBoxLayout()
        map_tab.setLayout(map_main_layout)
        
        # Create sidebar for map controls (scrollable so labels never overlap)
        map_sidebar_scroll = QScrollArea()
        map_sidebar_scroll.setFixedWidth(250)
        map_sidebar_scroll.setWidgetResizable(False)
        map_sidebar_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        map_sidebar_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        map_sidebar_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        map_sidebar = QWidget()
        map_sidebar_layout = QVBoxLayout()
        map_sidebar.setLayout(map_sidebar_layout)
        map_sidebar_scroll.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        
        # Map info section
        map_info_label = QLabel("Map Info")
        map_info_label.setStyleSheet("font-weight: bold; font-size: 14px;")
        map_sidebar_layout.addWidget(map_info_label)
        map_info_text = QLabel("")
        map_info_text.setWordWrap(True)
        map_info_text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        map_info_scroll = QScrollArea()
        map_info_scroll.setWidget(map_info_text)
        map_info_scroll.setWidgetResizable(True)
        map_info_scroll.setMinimumHeight(120)
        map_info_scroll.setMaximumHeight(400)
        map_info_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        map_info_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        map_sidebar_layout.addWidget(map_info_scroll)
        
        map_sidebar_layout.addWidget(QLabel(""))  # Spacer
        
        # Line creation section
        line_creation_label = QLabel("Create Line")
        line_creation_label.setStyleSheet("font-weight: bold; font-size: 14px;")
        map_sidebar_layout.addWidget(line_creation_label)
        
        create_line_btn = QPushButton("Start New Line")
        map_sidebar_layout.addWidget(create_line_btn)
        # Snap to streets: can be switched on and off while a line or extension is being drawn
        # (each point keeps the setting it was clicked with; snapped points show green).
        snap_streets_check = QCheckBox("Snap points to streets")
        snap_streets_check.setToolTip(
            "When on, each point you click moves to the nearest street or existing line, and between two "
            "snapped points the route follows the streets and lines. You can switch it on and off while drawing.")
        snap_streets_check.toggled.connect(lambda on, pid=player_id: self._set_map_snap_to_streets(pid, on))
        map_sidebar_layout.addWidget(snap_streets_check)
        player_tabs_dict['snap_streets_check'] = snap_streets_check
        
        line_name_input = QLineEdit()
        line_name_input.setPlaceholderText("Line name...")
        map_sidebar_layout.addWidget(line_name_input)
        
        line_points_label = QLabel("Points: 0")
        map_sidebar_layout.addWidget(line_points_label)
        
        finish_line_btn = QPushButton("Finish Line")
        finish_line_btn.setEnabled(False)
        map_sidebar_layout.addWidget(finish_line_btn)
        
        cancel_line_btn = QPushButton("Cancel")
        cancel_line_btn.setEnabled(False)
        map_sidebar_layout.addWidget(cancel_line_btn)
        
        extend_line_btn = QPushButton("Extend Line")
        map_sidebar_layout.addWidget(extend_line_btn)
        
        extend_line_combo = QComboBox()
        extend_line_combo.addItem("Select line...")
        map_sidebar_layout.addWidget(extend_line_combo)
        
        extend_line_points_label = QLabel("Points: 0")
        map_sidebar_layout.addWidget(extend_line_points_label)
        
        finish_extend_btn = QPushButton("Finish Extend")
        finish_extend_btn.setEnabled(False)
        map_sidebar_layout.addWidget(finish_extend_btn)
        
        cancel_extend_btn = QPushButton("Cancel Extend")
        cancel_extend_btn.setEnabled(False)
        map_sidebar_layout.addWidget(cancel_extend_btn)

        map_sidebar_layout.addWidget(QLabel(""))

        duplicate_label = QLabel("Duplicate Line")
        duplicate_label.setStyleSheet("font-weight: bold; font-size: 14px;")
        map_sidebar_layout.addWidget(duplicate_label)
        duplicate_line_combo = QComboBox()
        duplicate_line_combo.addItem("Select line...")
        map_sidebar_layout.addWidget(duplicate_line_combo)
        duplicate_line_btn = QPushButton("Duplicate…")
        duplicate_line_btn.setToolTip("A second line on the same track, free: choose its name and stations.")
        map_sidebar_layout.addWidget(duplicate_line_btn)
        duplicate_segment_btn = QPushButton("Duplicate Segment…")
        duplicate_segment_btn.setToolTip("A new line on part of this one's track, free: click where it starts and ends.")
        map_sidebar_layout.addWidget(duplicate_segment_btn)
        duplicate_points_label = QLabel("Clicks: 0/2")
        map_sidebar_layout.addWidget(duplicate_points_label)
        cancel_duplicate_btn = QPushButton("Cancel Duplicate Segment")
        cancel_duplicate_btn.setEnabled(False)
        map_sidebar_layout.addWidget(cancel_duplicate_btn)
        player_tabs_dict.update(
            duplicate_line_combo=duplicate_line_combo, duplicate_line_btn=duplicate_line_btn,
            duplicate_segment_btn=duplicate_segment_btn, duplicate_points_label=duplicate_points_label,
            cancel_duplicate_btn=cancel_duplicate_btn)

        map_sidebar_layout.addWidget(QLabel(""))

        sell_segment_label = QLabel("Sell Line Segment")
        sell_segment_label.setStyleSheet("font-weight: bold; font-size: 14px;")
        map_sidebar_layout.addWidget(sell_segment_label)

        sell_segment_btn = QPushButton("Sell Segment")
        map_sidebar_layout.addWidget(sell_segment_btn)

        sell_segment_combo = QComboBox()
        sell_segment_combo.addItem("Select line...")
        map_sidebar_layout.addWidget(sell_segment_combo)

        sell_segment_points_label = QLabel("Clicks: 0/2")
        map_sidebar_layout.addWidget(sell_segment_points_label)

        cancel_sell_segment_btn = QPushButton("Cancel Sell Segment")
        cancel_sell_segment_btn.setEnabled(False)
        map_sidebar_layout.addWidget(cancel_sell_segment_btn)

        map_sidebar_layout.addWidget(QLabel(""))

        sell_line_label = QLabel("Sell Entire Line")
        sell_line_label.setStyleSheet("font-weight: bold; font-size: 14px;")
        map_sidebar_layout.addWidget(sell_line_label)

        sell_line_btn = QPushButton("Sell Line")
        map_sidebar_layout.addWidget(sell_line_btn)

        sell_line_combo = QComboBox()
        sell_line_combo.addItem("Select line...")
        map_sidebar_layout.addWidget(sell_line_combo)
        
        map_sidebar_layout.addWidget(QLabel(""))  # Spacer
        
        # Station widgets kept hidden - used when "Add Station" on map is clicked (with confirm dialog)
        create_station_btn = None
        station_name_input = QLineEdit()
        station_name_input.setPlaceholderText("Station name...")
        station_line_combo = QComboBox()
        station_line_combo.addItem("Select line...")
        _hidden_station_widget = QWidget()
        _hidden_station_layout = QVBoxLayout()
        _hidden_station_widget.setLayout(_hidden_station_layout)
        _hidden_station_layout.addWidget(station_name_input)
        _hidden_station_layout.addWidget(station_line_combo)
        _hidden_station_widget.setVisible(False)
        map_sidebar_layout.addWidget(_hidden_station_widget)
        
        # Edit mode section (only shown when edit mode is enabled)
        map_sidebar_layout.addStretch()  # Push everything to top
        map_sidebar.adjustSize()
        map_sidebar.setMinimumHeight(map_sidebar.sizeHint().height())
        map_sidebar_scroll.setWidget(map_sidebar)

        # Add sidebar to main layout (fixed width, no stretch)
        logger.debug("Adding sidebar to map_main_layout")
        map_main_layout.addWidget(map_sidebar_scroll, 0)  # Stretch factor 0 - fixed width
        logger.debug("Sidebar added, map_main_layout count: %d", map_main_layout.count())
        
        # Map pane: QWidget container so QWebEngineView gets stable geometry when the tab is shown.
        map_container = QWidget()
        map_container.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        map_container.setMinimumSize(320, 200)
        map_layout = QVBoxLayout()
        map_layout.setContentsMargins(5, 5, 5, 5)
        map_layout.setSpacing(5)
        map_container.setLayout(map_layout)
        logger.debug("map_layout created: %s", map_layout)
        map_main_layout.addWidget(map_container, 1)
        logger.debug("map_container added to map_main_layout, count: %d", map_main_layout.count())
        
        logger.debug("Adding map_tab to player_tabs")
        # The player's own map is always on screen (top right of the player's tab), not a
        # sub-tab; other players' tabs have no map.
        map_tab_index = -1
        
        # Add tab change handler to create QWebEngineView when map tab becomes visible
        def on_player_tab_changed(index):
            """Handle tab changes - ensure map web view is ready when Map tab becomes visible."""
            from PyQt6.QtCore import QTimer
            try:
                if index == map_tab_index:
                    def on_map_tab_shown():
                        try:
                            self._ensure_map_web_view_ready(player_id)
                            web_view = player_tabs_dict.get(f'map_web_view_{player_id}')
                            if web_view is not None:
                                web_view.setFocus()
                        except Exception as e:
                            import traceback
                            logger.debug("Error preparing map on tab change: %s", e)
                            traceback.print_exc()
                    QTimer.singleShot(50, on_map_tab_shown)
            except Exception as e:
                import traceback
                logger.debug("Error in tab change handler: %s", e)
                traceback.print_exc()
        
        player_tabs.currentChanged.connect(on_player_tab_changed)
        
        logger.debug("Storing references in player_tabs_dict")
        player_tabs_dict['map_sidebar'] = map_sidebar
        player_tabs_dict['map_sidebar_scroll'] = map_sidebar_scroll
        player_tabs_dict['map_info_text'] = map_info_text
        player_tabs_dict['map_tab_index'] = map_tab_index
        player_tabs_dict['create_line_btn'] = create_line_btn
        player_tabs_dict['line_name_input'] = line_name_input
        player_tabs_dict['line_points_label'] = line_points_label
        player_tabs_dict['map_main_layout'] = map_main_layout
        player_tabs_dict['map_tab'] = map_tab
        player_tabs_dict['map_container'] = map_container
        player_tabs_dict['map_layout'] = map_layout
        logger.debug("References stored. player_tabs_dict keys: %s", list(player_tabs_dict.keys()))
        logger.debug("map_layout stored: %s", player_tabs_dict.get('map_layout'))
        logger.debug("map_tab stored: %s", player_tabs_dict.get('map_tab'))
        logger.debug("Map tab creation complete for player %s", player_id)
        player_tabs_dict['finish_line_btn'] = finish_line_btn
        player_tabs_dict['cancel_line_btn'] = cancel_line_btn
        player_tabs_dict['extend_line_btn'] = extend_line_btn
        player_tabs_dict['extend_line_combo'] = extend_line_combo
        player_tabs_dict['extend_line_points_label'] = extend_line_points_label
        player_tabs_dict['finish_extend_btn'] = finish_extend_btn
        player_tabs_dict['cancel_extend_btn'] = cancel_extend_btn
        player_tabs_dict['sell_segment_btn'] = sell_segment_btn
        player_tabs_dict['sell_segment_combo'] = sell_segment_combo
        player_tabs_dict['sell_segment_points_label'] = sell_segment_points_label
        player_tabs_dict['cancel_sell_segment_btn'] = cancel_sell_segment_btn
        player_tabs_dict['sell_line_btn'] = sell_line_btn
        player_tabs_dict['sell_line_combo'] = sell_line_combo
        player_tabs_dict['create_station_btn'] = create_station_btn
        player_tabs_dict['station_name_input'] = station_name_input
        player_tabs_dict['station_line_combo'] = station_line_combo
        
        self._connect_map_sidebar_buttons(player_id, player_tabs_dict)
        construction_tab = QWidget()
        construction_layout = QVBoxLayout()
        construction_tab.setLayout(construction_layout)
        construction_subtabs = QTabWidget()
        construction_layout.addWidget(construction_subtabs)
        in_progress_tab = QWidget()
        in_progress_scroll = QScrollArea()
        in_progress_scroll.setWidgetResizable(True)
        in_progress_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        in_progress_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        in_progress_widget = QWidget()
        in_progress_layout = QVBoxLayout()
        in_progress_widget.setLayout(in_progress_layout)
        in_progress_scroll.setWidget(in_progress_widget)
        construction_subtabs.addTab(in_progress_scroll, "In-Progress Jobs")
        complete_jobs_tab = QWidget()
        complete_jobs_scroll = QScrollArea()
        complete_jobs_scroll.setWidgetResizable(True)
        complete_jobs_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        complete_jobs_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        complete_jobs_widget = QWidget()
        complete_jobs_layout = QVBoxLayout()
        complete_jobs_widget.setLayout(complete_jobs_layout)
        complete_jobs_scroll.setWidget(complete_jobs_widget)
        construction_subtabs.addTab(complete_jobs_scroll, "Complete Jobs")
        player_tabs.addTab(construction_tab, "Construction")
        # Refresh construction tab when it's opened/switched
        def on_construction_tab_changed(index):
            if player_tabs.currentWidget() == construction_tab:
                self.refresh_construction_tab()
        player_tabs.currentChanged.connect(on_construction_tab_changed)
        # Also refresh when construction subtabs are switched
        def on_construction_subtab_changed(index):
            self.refresh_construction_tab()
        construction_subtabs.currentChanged.connect(on_construction_subtab_changed)
        gov_tab = None
        gov_layout = None
        if not for_other_player:
            # Government sub-tab (per player)
            gov_tab = QWidget()
            gov_main_layout = QVBoxLayout()
            gov_tab.setLayout(gov_main_layout)
            gov_scroll = QScrollArea()
            gov_scroll.setWidgetResizable(True)
            gov_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            gov_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            gov_content = QWidget()
            gov_content.setMinimumSize(400, 450)
            gov_layout = QVBoxLayout()
            gov_content.setLayout(gov_layout)
            gov_scroll.setWidget(gov_content)
            gov_main_layout.addWidget(gov_scroll)
            player_tabs.addTab(gov_tab, "Government")

            def on_player_tab_changed(idx):
                if player_tabs.widget(idx) == gov_tab:
                    self._display_government_for_player(player, gov_layout)
                elif law_tab and player_tabs.widget(idx) == law_tab:
                    self.DisplayLawInfo(player)
                elif finance_tab and player_tabs.widget(idx) == finance_tab:
                    self._on_finance_tab_shown()

            player_tabs.currentChanged.connect(on_player_tab_changed)
        player_tabs_dict['government_tab'] = gov_tab
        player_tabs_dict['government_layout'] = gov_layout
        player_tabs_dict['assets_tab'] = assets_tab
        player_tabs_dict['assets_subtabs'] = assets_subtabs
        # Every tab refreshes when it is opened (Assets' sub-tabs, and other players' Lines,
        # Workers and Rolling Stock tabs, which sit directly in their company tab).
        assets_subtabs.currentChanged.connect(
            lambda _i, pid=player_id: QTimer.singleShot(0, lambda: self._refresh_opened_subtab(pid)))
        player_tabs.currentChanged.connect(
            lambda _i, pid=player_id: QTimer.singleShot(0, lambda: self._refresh_opened_subtab(pid)))
        player_tabs_dict['lines_tab'] = lines_tab
        player_tabs_dict['lines_layout'] = lines_layout
        player_tabs_dict['lines_scroll'] = lines_scroll
        player_tabs_dict['lines_scroll_layout'] = lines_scroll_layout
        player_tabs_dict['rolling_stock_tab'] = rolling_stock_tab
        player_tabs_dict['rolling_stock_tabs'] = rolling_stock_tabs
        player_tabs_dict['rolling_stock_trainsets_tab'] = rolling_stock_trainsets_tab
        player_tabs_dict['rolling_stock_trainsets_layout'] = rolling_stock_trainsets_layout
        player_tabs_dict['rolling_stock_trainsets_content_layout'] = rolling_stock_trainsets_content_layout
        player_tabs_dict['rolling_stock_locomotives_tab'] = rolling_stock_locomotives_tab
        player_tabs_dict['rolling_stock_locomotives_layout'] = rolling_stock_locomotives_layout
        player_tabs_dict['rolling_stock_locomotives_content_layout'] = rolling_stock_locomotives_content_layout
        player_tabs_dict['rolling_stock_railcars_tab'] = rolling_stock_railcars_tab
        player_tabs_dict['rolling_stock_railcars_layout'] = rolling_stock_railcars_layout
        player_tabs_dict['rolling_stock_railcars_content_layout'] = rolling_stock_railcars_content_layout
        player_tabs_dict['railcars_inner_layout'] = rolling_stock_railcars_content_layout
        player_tabs_dict['workers_tab'] = workers_tab
        player_tabs_dict['workers_layout'] = workers_layout
        player_tabs_dict['workers_scroll'] = workers_scroll
        player_tabs_dict['workers_scroll_layout'] = workers_scroll_layout
        player_tabs_dict['law_tab'] = law_tab
        player_tabs_dict['law_layout'] = law_layout
        if not for_other_player:
            player_tabs_dict['propose_merge_btn'] = propose_merge_btn
        player_tabs_dict['marketplace_tab'] = marketplace_tab
        player_tabs_dict['marketplace_main_layout'] = marketplace_main_layout
        player_tabs_dict['marketplace_tabs'] = marketplace_tabs
        player_tabs_dict['marketplace_lines_tab'] = marketplace_lines_tab
        player_tabs_dict['marketplace_lines_layout'] = marketplace_lines_layout
        player_tabs_dict['marketplace_trainsets_tab'] = marketplace_trainsets_tab
        player_tabs_dict['marketplace_trainsets_layout'] = marketplace_trainsets_layout
        player_tabs_dict['marketplace_locomotives_tab'] = marketplace_locomotives_tab
        player_tabs_dict['marketplace_locomotives_layout'] = marketplace_locomotives_layout
        player_tabs_dict['marketplace_ferries_tab'] = marketplace_ferries_tab
        player_tabs_dict['marketplace_ferries_layout'] = marketplace_ferries_layout
        player_tabs_dict['marketplace_horses_trolleys_tab'] = marketplace_horses_trolleys_tab
        player_tabs_dict['marketplace_horses_trolleys_layout'] = marketplace_horses_trolleys_layout
        player_tabs_dict['marketplace_buses_tab'] = marketplace_buses_tab
        player_tabs_dict['marketplace_buses_layout'] = marketplace_buses_layout
        player_tabs_dict['marketplace_railcars_tab'] = marketplace_railcars_tab
        player_tabs_dict['marketplace_railcars_layout'] = marketplace_railcars_layout
        player_tabs_dict['marketplace_resources_tab'] = marketplace_resources_tab
        player_tabs_dict['marketplace_resources_layout'] = marketplace_resources_layout
        player_tabs_dict['map_tab'] = map_tab
        player_tabs_dict['map_container'] = map_container
        player_tabs_dict['map_layout'] = map_layout
        player_tabs_dict['construction_tab'] = construction_tab
        player_tabs_dict['construction_layout'] = construction_layout
        player_tabs_dict['construction_subtabs'] = construction_subtabs
        player_tabs_dict['in_progress_layout'] = in_progress_layout
        player_tabs_dict['complete_jobs_layout'] = complete_jobs_layout
        # Required by _open_active_player_subtab / Corporation menu (Show Map Tab, etc.)
        player_tabs_dict['player_tabs'] = player_tabs
        self.player_tabs_dict[player_id] = player_tabs_dict
        if for_other_player:
            return player_tabs
        # Player's own tab: status column on the left; on the right the map above the
        # other sub-tabs, with a draggable divider between them.
        root = QWidget()
        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(4)
        status_holder = QWidget()
        status_holder.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        status_holder_layout = QVBoxLayout(status_holder)
        status_holder_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.addWidget(status_holder, 0)
        map_and_tabs = QSplitter(Qt.Orientation.Vertical)
        map_and_tabs.setChildrenCollapsible(False)
        map_and_tabs.addWidget(map_tab)
        map_and_tabs.addWidget(player_tabs)
        player_tabs.setMinimumHeight(180)
        map_and_tabs.setStretchFactor(0, 11)
        map_and_tabs.setStretchFactor(1, 9)
        map_and_tabs.setSizes([550, 450])
        map_and_tabs.splitterMoved.connect(lambda *_a: self._invalidate_all_map_web_views())
        root_layout.addWidget(map_and_tabs, 1)
        player_tabs_dict['player_root'] = root
        player_tabs_dict['status_holder'] = status_holder
        player_tabs_dict['status_holder_layout'] = status_holder_layout
        player_tabs_dict['map_and_tabs_splitter'] = map_and_tabs
        self._player_tabs_keepalive.append(root)
        return root

    # A bankrupt player's own tab keeps only these, for watching the game.
    ELIMINATED_PLAYER_TABS = ('Marketplace', 'Government')

    def _eliminated_player_ids(self) -> set:
        ops = getattr(self, 'operations', None)
        if ops is None:
            return set()
        try:
            return {ops.get_player_id(p) for p in ops.get_players() if ops.is_player_eliminated(p)}
        except Exception:
            return set()

    def _reduce_eliminated_player_tabs(self) -> None:
        """A player who has gone bankrupt keeps their tab, but with only the Marketplace and
        Government tabs inside it (and no controls: see _strip_other_player_controls)."""
        out = self._eliminated_player_ids()
        for pid, tabs_dict in (getattr(self, 'player_tabs_dict', None) or {}).items():
            if pid not in out or not isinstance(tabs_dict, dict):
                continue
            root = tabs_dict.get('player_tabs')
            if root is None:
                continue
            try:
                for i in reversed(range(root.count())):
                    if root.tabText(i) not in self.ELIMINATED_PLAYER_TABS:
                        root.removeTab(i)
            except RuntimeError:
                continue

    def _strip_other_player_controls(self) -> None:
        """Other players' tabs, and the tabs of a player who has gone bankrupt, are for viewing
        only: hide every control that acts (buttons, check boxes, lists, number and text inputs)
        wherever the displays rebuilt them."""
        from PyQt6.QtWidgets import (
            QAbstractButton, QAbstractSpinBox, QComboBox, QLineEdit, QSlider, QTabBar,
        )
        out = self._eliminated_player_ids()
        if out:
            self._reduce_eliminated_player_tabs()
        for pid, tabs_dict in (getattr(self, 'player_tabs_dict', None) or {}).items():
            if not isinstance(tabs_dict, dict):
                continue
            if not tabs_dict.get('for_other_player') and pid not in out:
                continue
            root = tabs_dict.get('player_tabs')
            if root is None:
                continue
            try:
                widgets = root.findChildren((QAbstractButton, QAbstractSpinBox, QComboBox, QLineEdit, QSlider))
            except (RuntimeError, TypeError):
                continue
            for widget in widgets:
                try:
                    if widget.isHidden():
                        continue
                    parent = widget.parentWidget()
                    if isinstance(parent, QTabBar):
                        continue  # the tab bar's own scroll arrows
                    if isinstance(parent, (QAbstractSpinBox, QComboBox)):
                        continue  # hidden with its spin box or list
                    widget.hide()
                except RuntimeError:
                    pass

    def add_message(self, msg: str, target: dict = None, popup: bool = False, level: str = None):
        """Add a one-line message to all players' Messages tabs. New messages appear on top, below
        the year's end-of-year messages (_year_end_messages; see _message_display_order).
        Messages expire after 2 years. ``target`` says where double-clicking it goes ({'tab':
        subtab name} or {'map': (x, y)}); without one it is worked out from the text. A pop-up
        turned into a message (``popup``) is skipped when the same news was just added."""
        if not msg or not msg.strip():
            return
        msg = " ".join(msg.split())[:300]
        if not hasattr(self, '_game_messages'):
            self._game_messages = []
        if popup:
            for recent in self._game_messages[:6]:
                text = recent[0] if isinstance(recent, tuple) else str(recent)
                body = msg.split(": ", 1)[-1]
                if body and (body in text or text in msg):
                    self._show_newest_message()
                    return
        if self._duplicate_of_recent_message(msg, popup):
            if popup:
                self._show_newest_message()
            return
        current_year = self.operations.get_year() if self.operations else 1830
        if target is None:
            try:
                target = self._message_target(msg)
            except Exception:
                target = None
        # How urgent: worked out from the text unless given; the text can only raise it.
        inferred = self._message_level(msg)
        rank = {None: 0, 'important': 1, 'urgent': 2}
        if rank.get(inferred, 0) > rank.get(level, 0):
            level = inferred
        year_end = bool(getattr(self, '_adding_year_end_messages', 0))
        self._game_messages.insert(0, (msg, current_year, target, level, year_end))
        self._prune_old_messages()
        # (an answer to what the player just clicked is scrolled to, as it may be below those)
        self._refresh_messages_display(show_newest=popup and not year_end, show_top=year_end)

    def _show_newest_message(self):
        """Scroll to the newest message: it already says what a pop-up was about to."""
        if not getattr(self, '_adding_year_end_messages', 0):
            self._refresh_messages_display(show_newest=True)

    @contextlib.contextmanager
    def _year_end_messages(self):
        """Messages added inside belong to the end-of-year sequence: they stay on top of their year."""
        self._adding_year_end_messages = getattr(self, '_adding_year_end_messages', 0) + 1
        try:
            yield
        finally:
            self._adding_year_end_messages -= 1

    @staticmethod
    def _message_display_order(years, year_end, levels) -> list:
        """The order to show messages in (positions in the newest-first lists given): by year, newest
        first; in a year the end-of-year messages on top, urgent, then important, then the others;
        then the rest, newest first."""
        rank = {'urgent': 0, 'important': 1}
        return sorted(range(len(levels)), key=lambda i: (
            -(years[i] or 0), not year_end[i], rank.get(levels[i], 2) if year_end[i] else 0, i))

    DUPLICATE_MESSAGE_SECONDS = 5.0
    DUPLICATE_MESSAGE_OVERLAP = 0.75

    @staticmethod
    def _message_words(msg: str) -> set:
        return {w for w in re.findall(r"[a-z0-9$]+", (msg or '').lower()) if len(w) >= 3}

    def _duplicate_of_recent_message(self, msg: str, popup: bool) -> bool:
        """True when this says again what a message from a moment ago said: an OK pop-up turned
        into a message after the action posted its own confirmation, or the other way round.
        (Two messages the game posts itself are never merged: e.g. one strike warning per company.)"""
        import time
        now = time.monotonic()
        words = self._message_words(msg)
        recent = [r for r in getattr(self, '_recent_message_words', []) if now - r[0] <= self.DUPLICATE_MESSAGE_SECONDS]
        duplicate = False
        for _t, other, other_popup in recent:
            if not (popup or other_popup) or not words or not other:
                continue
            shorter = min(len(words), len(other))
            if len(words & other) >= self.DUPLICATE_MESSAGE_OVERLAP * shorter:
                duplicate = True
                break
        if not duplicate:
            recent.append((now, words, bool(popup)))
        self._recent_message_words = recent[-12:]
        return duplicate

    # Words that make a message urgent (bold red) or important (bold orange).
    _URGENT_MESSAGE_WORDS = ('strike', 'bankrupt', 'eliminated', 'seized', 'connection to the server lost',
                             'natural disaster', 'stayed in debt', 'cannot afford', 'out of money')
    _IMPORTANT_MESSAGE_WORDS = ('lawsuit', 'sued', 'war declared', 'war ended', 'draft call-up', 'turned away',
                                'workshop', 'maintenance:', 'loan', 'new company', 'entered the market',
                                'merged', 'takes over', 'audit', 'damaged', 'repair', 'fine', 'wins')

    def _message_level(self, msg: str):
        """'urgent', 'important' or None for an ordinary message."""
        text = (msg or '').lower()
        if any(w in text for w in self._URGENT_MESSAGE_WORDS):
            return 'urgent'
        if any(w in text for w in self._IMPORTANT_MESSAGE_WORDS):
            return 'important'
        return None

    # Words in a message and the tab it is about (first match wins).
    _MESSAGE_TAB_KEYWORDS = (
        (('strike', 'worker', 'rented', 'draft call-up', 'engineer', 'lawyer'), 'Workers'),
        (('lawsuit', 'sued', ' law', 'lobby', 'lobbying'), 'Law'),
        (('election', 'government', 'congress', 'seat'), 'Government'),
        (('loan', 'grant', 'tax', 'seized', 'bank', 'profit', 'net ', 'finances', 'year '), 'Finance'),
        (('trainset', 'railcar', 'locomotive', 'vehicle', 'purchased', 'workshop', 'maintenance:'), 'Rolling Stock'),
        (('construction', 'extension', 'build'), 'Construction'),
    )

    def _message_target(self, msg: str):
        """Where a message is about: a line or station on the map, else the tab it concerns."""
        ops = self.operations
        if not ops:
            return None
        text = msg.lower()
        game_map = ops.get_map()
        best = None
        for name, line in (ops.get_map_lines() or {}).items():
            if name and len(name) >= 3 and name.lower() in text and (best is None or len(name) > len(best[0])):
                route = list(ops.get_line_route(line) or [])
                if route:
                    mid = route[len(route) // 2]
                    best = (name, (float(mid[0]), float(mid[1])))
        for station in (getattr(game_map, 'stations', None) or []):
            name = getattr(station, 'name', '') or ''
            if name and len(name) >= 4 and name.lower() in text and (best is None or len(name) > len(best[0])):
                best = (name, (float(station.get_x()), float(station.get_y())))
        if best is not None:
            return {'map': best[1], 'label': best[0]}
        for words, tab in self._MESSAGE_TAB_KEYWORDS:
            if any(w in text for w in words):
                return {'tab': tab}
        return None

    def _on_message_double_clicked(self, item):
        """Go to where the message happened: the map location, or the tab it concerns."""
        target = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        if not isinstance(target, dict):
            return
        self._open_current_player_tab()
        if target.get('map'):
            # (The player's map is always on screen beside the tabs: centre it there.)
            x, y = target['map']
            game_map = self.operations.get_map() if self.operations else None
            latlon = self._grid_point_to_map_latlon(x, y, game_map) if game_map else None
            if not latlon:
                return
            js = ("if (window.mapInstance) { window.mapInstance.setView("
                  f"[{latlon[0]}, {latlon[1]}], Math.max(window.mapInstance.getZoom(), 14)); }} void 0;")
            d = self.player_tabs_dict.get(self.current_player_index, {})
            page = self._safe_get_webview_page(d.get(f'map_web_view_{self.current_player_index}'))
            if page:
                page.runJavaScript(js)
        elif target.get('tab'):
            if target['tab'] in ('News Log',):
                self._focus_main_tab_by_title(target['tab'])
            else:
                self._open_active_player_subtab(target['tab'])

    def _prune_old_messages(self):
        """Remove messages older than 2 years."""
        if not self.operations:
            return
        current_year = self.operations.get_year()
        cutoff = current_year - 2
        migrated = []
        for item in getattr(self, '_game_messages', []):
            if isinstance(item, tuple):
                msg, year = item[0], item[1]
                target = item[2] if len(item) > 2 else None
                level = item[3] if len(item) > 3 else None
                if year >= cutoff:
                    migrated.append((msg, year, target, level, len(item) > 4 and bool(item[4])))
            else:
                migrated.append((item, current_year, None, None, False))
        self._game_messages = migrated

    def prune_and_refresh_messages(self):
        """Call when advancing year - prune old messages and refresh display."""
        self._prune_old_messages()
        self._refresh_messages_display()

    def _get_visible_messages(self):
        """Return messages that are still visible (within 2 years)."""
        items = getattr(self, '_game_messages', [])
        if not self.operations:
            return [m[0] if isinstance(m, tuple) else m for m in items]
        current_year = self.operations.get_year()
        cutoff = current_year - 2
        result = []
        for m in items:
            if isinstance(m, tuple):
                if m[1] >= cutoff:
                    result.append(m[0])
            else:
                result.append(m)
        return result

    _MESSAGE_LEVEL_COLORS = {'urgent': '#c62828', 'important': '#e67e00'}

    def _visible_message_entries(self):
        """(text, target) for the messages still shown (within 2 years), newest first."""
        items = getattr(self, '_game_messages', [])
        cutoff = (self.operations.get_year() - 2) if self.operations else None
        out = []
        for m in items:
            if isinstance(m, tuple):
                if cutoff is not None and m[1] < cutoff:
                    continue
                out.append((m[0], m[2] if len(m) > 2 else None, m[3] if len(m) > 3 else None))
            else:
                out.append((m, None, None))
        return out

    _STRIKE_MESSAGE_RE = re.compile(
        r"([^:;]+?): \d+ ([A-Za-z][A-Za-z ]*?)s (are threatening to strike|on strike)")
    _NEEDS_MONEY_RE = re.compile(r"needs \$([\d,]+)")

    def _players_named_in(self, text: str) -> list:
        ops = self.operations
        return [p for p in (ops.get_players() if ops else [])
                if (ops.get_player_name(p) or '') and ops.get_player_name(p) in text]

    def _message_resolved(self, msg: str) -> bool:
        """True when the trouble an urgent or important message is about is over (the strike
        averted or ended, the money found), so it is shown as an ordinary message."""
        ops = self.operations
        if not ops:
            return False
        text = msg or ''
        low = text.lower()
        try:
            if 'strike' in low:
                found = False
                for name, worker, kind in self._STRIKE_MESSAGE_RE.findall(text):
                    players = self._players_named_in(name)
                    if not players:
                        continue
                    found = True
                    rental = players[0].get_worker_rental(worker.strip())
                    if rental is None:
                        continue
                    if rental.is_on_strike() or (kind.startswith('are') and rental.is_underpaid()):
                        return False
                if found:
                    return True
                players = self._players_named_in(text) or [p for p in ops.get_active_players()]
                for p in players:
                    for rental in (getattr(p, 'worker_rentals', None) or {}).values():
                        if rental and (rental.is_on_strike() or rental.is_underpaid()):
                            return False
                return True
            if 'cannot afford' in low:
                need = self._NEEDS_MONEY_RE.search(text)
                players = self._players_named_in(text)
                if need and players:
                    return ops.get_player_money(players[0]) >= int(need.group(1).replace(',', ''))
                return False
            if 'stayed in debt' in low or 'out of money' in low:
                players = self._players_named_in(text)
                return bool(players) and all(ops.get_player_money(p) >= 0 for p in players)
        except Exception:
            return False
        return False

    def _visible_message_years(self) -> list:
        """(year, whether from the end-of-year sequence) of each message _visible_message_entries
        returns, in the same order."""
        items = getattr(self, '_game_messages', [])
        current = self.operations.get_year() if self.operations else None
        cutoff = (current - 2) if current is not None else None
        out = []
        for m in items:
            if isinstance(m, tuple):
                if cutoff is not None and m[1] < cutoff:
                    continue
                out.append((m[1], len(m) > 4 and bool(m[4])))
            else:
                out.append((current, False))
        return out

    def _year_separator_items(self, year) -> list:
        """A blank row, a bold rule naming the year of the messages below it, and a blank row."""
        rows = []
        for text in ("", f"━━━━━━━━━━  {year}  ━━━━━━━━━━", ""):
            item = QListWidgetItem(text)
            item.setFlags(Qt.ItemFlag.ItemIsEnabled)   # not selectable, nowhere to go
            if text:
                font = item.font()
                font.setBold(True)
                item.setFont(font)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            rows.append(item)
        return rows

    def _message_levels_now(self, visible) -> list:
        """Each visible message's level, None once what it warned about is resolved."""
        return [None if level and self._message_resolved(msg) else level for msg, _t, level in visible]

    # What a message is about, for its icon (first match wins); anything else is game info.
    _MESSAGE_CATEGORY_WORDS = (
        ('workers', r"\b(strikes?|striking|workers?|engineers?|lawyers?|draft|salary|salaries|wages|hired|fired|rented)\b"),
        ('law', r"\b(lawsuits?|sued|sues|laws?|lobby|lobbying|lobbied|court|damages|act|bill|congress)\b"),
        ('trainsets', r"\b(trainsets?|railcars?|locomotives?|vehicles?|trains?|buses|ferries|boats?|workshop|maintenance)\b"),
        ('lines', r"\b(lines?|extensions?|stations?|stops?|construction|track|routes?|built)\b"),
    )

    def _message_category(self, msg: str) -> str:
        text = (msg or '').lower()
        for category, pattern in self._MESSAGE_CATEGORY_WORDS:
            if re.search(pattern, text):
                return category
        return 'info'

    def _message_icon(self, category: str):
        """Icon beside a message: lines, trainsets, workers, law, or the "i" for game info."""
        cache = getattr(self, '_message_icon_cache', None)
        if cache is None:
            cache = self._message_icon_cache = {}
        icon = cache.get(category)
        if icon is None:
            icon = cache[category] = self._draw_message_icon(category)
        return icon

    def _draw_message_icon(self, category: str):
        if category not in ('lines', 'trainsets', 'workers', 'law'):
            return self.style().standardIcon(QStyle.StandardPixmap.SP_MessageBoxInformation)
        from PyQt6.QtCore import QPointF, QRectF
        pm = QPixmap(32, 32)
        pm.fill(QColor(0, 0, 0, 0))
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        ink = QColor('#37474f')
        if category == 'lines':          # a route with three stops
            p.setPen(QPen(QColor('#1565c0'), 4))
            p.drawPolyline([QPointF(4, 26), QPointF(13, 12), QPointF(20, 20), QPointF(28, 6)])
            p.setPen(QPen(QColor('#1565c0'), 2))
            p.setBrush(QBrush(QColor('white')))
            for x, y in ((4, 26), (20, 20), (28, 6)):
                p.drawEllipse(QPointF(x, y), 3.5, 3.5)
        elif category == 'trainsets':    # a train: body, window, wheels
            p.setPen(QPen(ink, 2))
            p.setBrush(QBrush(QColor('#c62828')))
            p.drawRoundedRect(QRectF(4, 7, 24, 15), 3, 3)
            p.setBrush(QBrush(QColor('#e3f2fd')))
            p.drawRect(QRectF(8, 10, 7, 5))
            p.drawRect(QRectF(18, 10, 7, 5))
            p.setBrush(QBrush(ink))
            p.drawEllipse(QPointF(10, 25), 3, 3)
            p.drawEllipse(QPointF(22, 25), 3, 3)
        elif category == 'workers':      # a person in a hard hat
            p.setPen(QPen(ink, 2))
            p.setBrush(QBrush(QColor('#ffcc80')))
            p.drawEllipse(QPointF(16, 12), 5, 5)
            p.setBrush(QBrush(QColor('#f9a825')))
            p.drawChord(QRectF(10, 4, 12, 10), 0, 180 * 16)
            p.drawLine(QPointF(8, 9), QPointF(24, 9))
            p.setBrush(QBrush(QColor('#1565c0')))
            p.drawRoundedRect(QRectF(8, 18, 16, 12), 4, 4)
        else:                            # law: scales of justice
            p.setPen(QPen(ink, 2.2))
            p.drawLine(QPointF(16, 4), QPointF(16, 27))
            p.drawLine(QPointF(10, 28), QPointF(22, 28))
            p.drawLine(QPointF(5, 8), QPointF(27, 8))
            p.setBrush(QBrush(QColor('#ffd54f')))
            for cx in (7, 25):
                p.drawLine(QPointF(cx, 8), QPointF(cx - 4, 18))
                p.drawLine(QPointF(cx, 8), QPointF(cx + 4, 18))
                p.drawChord(QRectF(cx - 5, 13, 10, 9), 180 * 16, 180 * 16)
        p.end()
        return QIcon(pm)

    def _check_resolved_messages(self):
        try:
            levels = self._message_levels_now(self._visible_message_entries())
        except Exception:
            return
        if levels != getattr(self, '_shown_message_levels', None):
            self._refresh_messages_display()

    def _refresh_messages_display(self, show_newest: bool = False, show_top: bool = False):
        """Refresh message widgets with visible messages (after prune). Double-clicking a
        message goes to where it happened. Urgent and important messages whose trouble is over
        show as ordinary ones."""
        visible = self._visible_message_entries()
        years = self._visible_message_years()
        if len(years) != len(visible):
            years = [(None, False)] * len(visible)
        levels = self._message_levels_now(visible)
        self._shown_message_levels = levels
        order = self._message_display_order([y for y, _e in years], [e for _y, e in years], levels)
        visible = [(visible[i][0], visible[i][1], levels[i]) for i in order]
        years = [years[i][0] for i in order]
        newest = order.index(0) if show_newest and order else None   # (its place in the list)
        if getattr(self, '_resolved_messages_timer', None) is None:
            self._resolved_messages_timer = QTimer(self)
            self._resolved_messages_timer.setInterval(1000)
            self._resolved_messages_timer.timeout.connect(self._check_resolved_messages)
            self._resolved_messages_timer.start()
        for w in getattr(self, '_message_widgets', []):
            if w is not None and hasattr(w, 'clear'):
                try:
                    if not getattr(w, '_message_links_connected', False) and hasattr(w, 'itemDoubleClicked'):
                        w.itemDoubleClicked.connect(self._on_message_double_clicked)
                        w._message_links_connected = True
                    if not getattr(w, '_message_rows_styled', False):
                        # Every message on its own clearly separate row, with its icon.
                        w.setSpacing(2)
                        w.setAlternatingRowColors(True)
                        w.setIconSize(QSize(16, 16))
                        w._message_rows_styled = True
                    w.clear()
                    prev_year = None
                    for place, ((msg, target, level), year) in enumerate(zip(visible, years)):
                        if prev_year is not None and year is not None and year != prev_year:
                            for sep in self._year_separator_items(year):   # between years
                                w.addItem(sep)
                        if year is not None:
                            prev_year = year
                        item = QListWidgetItem(self._message_icon(self._message_category(msg)), msg)
                        if level in self._MESSAGE_LEVEL_COLORS:
                            font = item.font()
                            font.setBold(True)
                            item.setFont(font)
                            item.setForeground(QColor(self._MESSAGE_LEVEL_COLORS[level]))
                        if target:
                            item.setData(Qt.ItemDataRole.UserRole, target)
                            where = target.get('label') or target.get('tab') or 'the map'
                            item.setToolTip(f"Double-click to go to {where}")
                        w.addItem(item)
                        if place == newest:
                            newest_item = item
                    if newest is not None:
                        w.scrollToItem(newest_item)
                    elif show_top:
                        w.scrollToTop()
                except Exception as e:
                    logger.debug("_refresh_messages_display error: %s", e)

    def _display_government_for_player(self, player, layout):
        """Populate a layout with government chamber and controls for the given player."""
        if not self.operations or not player:
            return
        while layout.count():
            item = layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.add_year_display_to_tab(layout, include_end_year_button=False)
        seats = self.operations.get_government_seats_for_display(player)
        next_elec = self.operations.get_government_next_election_year()
        tax_mult = self.operations.get_government_tax_multiplier(player)
        # The National Congress chamber fills the left side; facts and controls on the right.
        body = QWidget()
        body_layout = QHBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(12)
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        title = QLabel("National Congress")
        title.setStyleSheet("font-weight: bold; font-size: 15px;")
        left_layout.addWidget(title)
        seats_with_allegiance = self.operations.get_government_seats_with_allegiance()
        player_names = [self.operations.get_player_name(p) for p in self.operations.get_players()]
        player_color_by_id = {
            self.operations.get_player_id(p): self.operations.get_player_color_index(p)
            for p in self.operations.get_players()
        }
        chamber = GovernmentChamberWidget(
            seats,
            on_lobby_seat=lambda idx, p=player: self._open_lobby_seat_dialog(p, idx),
            on_lobby_leader=lambda p=player: self._open_lobby_leader_dialog(p),
            seats_with_allegiance=seats_with_allegiance,
            player_names=player_names,
            player_color_by_id=player_color_by_id,
            district_info=self._district_info,
            on_show_district=lambda idx, p=player: self._show_district_on_map(p, idx),
        )
        left_layout.addWidget(chamber, 1)
        legend_row = QWidget()
        legend_layout = QHBoxLayout(legend_row)
        legend_layout.setContentsMargins(0, 0, 0, 0)
        legend_layout.setSpacing(4)
        for p in self.operations.get_active_players():
            color_idx = self.operations.get_player_color_index(p)
            legend_layout.addWidget(create_player_color_name_row(color_idx, self.operations.get_player_name(p)))
        from game_presets import ANTI_TRANSIT_PARTY_NAME
        party_swatch = QLabel(f"<span style='color:{ANTI_TRANSIT_PARTY_COLOR.name()}'>&#9632;</span> {ANTI_TRANSIT_PARTY_NAME}")
        legend_layout.addWidget(party_swatch)
        legend_layout.addStretch()
        left_layout.addWidget(legend_row)
        body_layout.addWidget(left, 3)

        right = QWidget()
        right.setMaximumWidth(360)
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        for text in (f"Next election: Year {next_elec} (every 6 years)",
                     f"Your tax multiplier: {tax_mult:.2f}x (1.0=normal, 0.75=favorable, 1.25=unfavorable)"):
            lbl = QLabel(text)
            lbl.setWordWrap(True)
            right_layout.addWidget(lbl)
        ranking = self.operations.get_government_favor_ranking()
        ranking_lines = []
        for pid, inf in ranking:
            if inf <= 0:
                continue
            try:
                p = self.operations.get_player_by_id(pid)
                name = self.operations.get_player_name(p)
                seats_controlled = self.operations.get_player_seats_controlled(pid)
                ranking_lines.append(f"• {name}: influence {inf:.1f}, {seats_controlled} seats")
            except (KeyError, AttributeError, TypeError):
                continue
        party_info = self.operations.get_anti_transit_party_summary()
        if party_info:
            ranking_lines.append(f"• {party_info['name']}: {party_info['seats']} seats, "
                                 f"funds ${party_info['money']:,} (income ${party_info['income']:,} a year)")
        ranking_label = QLabel("<b>Favor (by influence)</b><br>" + ("<br>".join(ranking_lines) if ranking_lines else "No players with influence"))
        ranking_label.setWordWrap(True)
        right_layout.addWidget(ranking_label)
        help_label = QLabel("Click or right-click a seat to lobby. Right-click for allegiance/influence. "
                            "Grey = unaffiliated. A seat won by lobbying changes hands at the next election. L = leader. "
                            "Every other seat has a district: its representative leans slightly toward companies "
                            "with a running line that stops there.")
        help_label.setWordWrap(True)
        right_layout.addWidget(help_label)
        lobby_btn = QPushButton("Lobby seats (pay government)")
        lobby_btn.clicked.connect(lambda checked=False, p=player: self.on_government_lobby_clicked(p))
        right_layout.addWidget(lobby_btn)
        refresh_btn = QPushButton("Refresh Government")
        refresh_btn.clicked.connect(lambda checked=False, p=player: self._display_government_for_player(p, layout))
        right_layout.addWidget(refresh_btn)
        right_layout.addStretch()
        body_layout.addWidget(right, 2)
        layout.addWidget(body, 1)

    def DisplayGovernmentInfo(self, player=None):
        """Display government seats and lobby controls. If player is None, refreshes all players' government tabs."""
        if not self.operations:
            return
        if player is not None:
            player_id = self.operations.get_player_id(player)
            layout = self.player_tabs_dict.get(player_id, {}).get('government_layout')
            if layout:
                try:
                    _ = layout.count()
                except RuntimeError:
                    return
                self._display_government_for_player(player, layout)
        else:
            for p in self.operations.get_players():
                pid = self.operations.get_player_id(p)
                layout = self.player_tabs_dict.get(pid, {}).get('government_layout')
                if layout:
                    try:
                        _ = layout.count()
                    except RuntimeError:
                        continue
                    self._display_government_for_player(p, layout)

    def _create_ai_watch_tab(self):
        """Create AI Watch tab for investigative mode - shows AI actions during end year and AI finances (all years)."""
        if hasattr(self, 'ai_watch_text') and self.ai_watch_text:
            return  # Already created
        from PyQt6.QtWidgets import QTextEdit, QVBoxLayout, QLabel, QScrollArea
        from PyQt6.QtCore import Qt
        ai_watch_tab = QWidget()
        layout = QVBoxLayout()
        ai_watch_tab.setLayout(layout)
        # AI actions - scrollable (QTextEdit has built-in scroll bars)
        ai_actions_label = QLabel("AI Actions")
        ai_actions_label.setStyleSheet("font-weight: bold;")
        layout.addWidget(ai_actions_label)
        self.ai_watch_text = QTextEdit()
        self.ai_watch_text.setReadOnly(True)
        self.ai_watch_text.setPlaceholderText("AI actions will appear here during End Year. Open this tab and click End Year to watch.")
        self.ai_watch_text.setMinimumHeight(120)
        self.ai_watch_text.setMaximumHeight(400)
        self.ai_watch_text.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        layout.addWidget(self.ai_watch_text, 1)
        # AI Finances (all years) — money up/down side by side
        ai_fin_label = QLabel("AI Finances (all years)")
        ai_fin_label.setStyleSheet("font-weight: bold; margin-top: 8px;")
        layout.addWidget(ai_fin_label)
        from PyQt6.QtWidgets import QHBoxLayout
        fin_row = QHBoxLayout()
        self.ai_watch_finances_down_text = QTextEdit()
        self.ai_watch_finances_down_text.setReadOnly(True)
        self.ai_watch_finances_down_text.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth)
        down_scroll = QScrollArea()
        down_scroll.setWidget(self.ai_watch_finances_down_text)
        down_scroll.setWidgetResizable(True)
        down_scroll.setMinimumHeight(120)
        down_scroll.setMaximumHeight(400)
        down_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        down_label = QLabel("Money down")
        down_label.setStyleSheet("font-weight: bold;")
        down_col = QVBoxLayout()
        down_col.addWidget(down_label)
        down_col.addWidget(down_scroll)
        down_wrap = QWidget()
        down_wrap.setLayout(down_col)
        self.ai_watch_finances_up_text = QTextEdit()
        self.ai_watch_finances_up_text.setReadOnly(True)
        self.ai_watch_finances_up_text.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth)
        up_scroll = QScrollArea()
        up_scroll.setWidget(self.ai_watch_finances_up_text)
        up_scroll.setWidgetResizable(True)
        up_scroll.setMinimumHeight(120)
        up_scroll.setMaximumHeight(400)
        up_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        up_label = QLabel("Money up")
        up_label.setStyleSheet("font-weight: bold;")
        up_col = QVBoxLayout()
        up_col.addWidget(up_label)
        up_col.addWidget(up_scroll)
        up_wrap = QWidget()
        up_wrap.setLayout(up_col)
        fin_row.addWidget(down_wrap, 1)
        fin_row.addWidget(up_wrap, 1)
        fin_row_widget = QWidget()
        fin_row_widget.setLayout(fin_row)
        layout.addWidget(fin_row_widget, 1)
        # Legacy alias for refresh code
        self.ai_watch_finances_text = self.ai_watch_finances_down_text
        self.tabs.addTab(ai_watch_tab, "AI Watch")

    def _on_ai_progress(self, player_name: str, description: str):
        """Append AI action (detailed description) to the AI Watch tab."""
        if hasattr(self, 'ai_watch_text') and self.ai_watch_text:
            self.ai_watch_text.append(f"{player_name}: {description}")
        if description.startswith(("Built line", "Extended line", "Bought line")):
            self._schedule_ai_map_refresh()

    def _schedule_ai_map_refresh(self):
        """Debounced map refresh so AI-built lines appear during the year, not only at year-end."""
        if not hasattr(self, '_ai_map_refresh_timer'):
            self._ai_map_refresh_timer = QTimer(self)
            self._ai_map_refresh_timer.setSingleShot(True)
            self._ai_map_refresh_timer.timeout.connect(self._refresh_map_after_ai_action)
        self._ai_map_refresh_timer.start(300)

    def _refresh_map_after_ai_action(self):
        """Lightweight map update only — never reload HTML (preserves in-progress line creation)."""
        if not self.operations:
            return
        try:
            game_map = self.operations.get_map()
            if game_map and hasattr(self, '_build_map_overview_text'):
                self._update_map_sidebars(self._build_map_overview_text(game_map))
            if hasattr(self, '_refresh_map_overlays'):
                self._refresh_map_overlays()
        except Exception as e:
            logger.debug("AI map refresh failed: %s", e)
        if hasattr(self, 'refresh_construction_tab'):
            self.refresh_construction_tab()

    def _any_map_edit_in_progress(self) -> bool:
        """True when a human is placing line/extension points (map HTML must not reload)."""
        tabs = getattr(self, 'player_tabs_dict', None) or {}
        for player_tabs in tabs.values():
            if not isinstance(player_tabs, dict):
                continue
            if player_tabs.get('line_creation_active') or player_tabs.get('line_extension_active'):
                return True
            if player_tabs.get('line_segment_sell_active') or player_tabs.get('duplicate_segment_active'):
                return True
            if player_tabs.get('line_creation_finishing') or player_tabs.get('line_extension_finishing'):
                return True
        return False

    def _set_line_creation_active(self, player_tabs_dict: dict, active: bool) -> None:
        if player_tabs_dict is not None:
            player_tabs_dict['line_creation_active'] = bool(active)
            if not active:
                player_tabs_dict['line_creation_finishing'] = False

    def _set_line_extension_active(self, player_tabs_dict: dict, active: bool) -> None:
        if player_tabs_dict is not None:
            player_tabs_dict['line_extension_active'] = bool(active)
            if not active:
                player_tabs_dict['line_extension_finishing'] = False

    def _set_line_segment_sell_active(self, player_tabs_dict: dict, active: bool) -> None:
        if player_tabs_dict is not None:
            player_tabs_dict['line_segment_sell_active'] = bool(active)
            if not active:
                player_tabs_dict['line_segment_sell_finishing'] = False

    def _create_news_log_tab(self):
        """Create a News Log tab with generated yearly newspaper-style articles."""
        if hasattr(self, 'news_log_browser') and self.news_log_browser:
            return
        news_tab = QWidget()
        news_layout = QVBoxLayout()
        news_tab.setLayout(news_layout)
        self.news_log_browser = QTextBrowser()
        self.news_log_browser.setReadOnly(True)
        self.news_log_browser.setOpenExternalLinks(True)
        self.news_log_browser.setPlaceholderText("Generated news articles will appear here after each year.")
        news_layout.addWidget(self.news_log_browser)
        self.tabs.addTab(news_tab, "News Log")
        self._refresh_news_log_tab()

    def _refresh_news_log_tab(self):
        """Refresh News Log tab from operations-managed article log."""
        if not hasattr(self, 'news_log_browser') or self.news_log_browser is None:
            return
        if not self.operations or not hasattr(self.operations, 'get_news_log'):
            self.news_log_browser.setPlainText("News log unavailable.")
            return
        items = self.operations.get_news_log(limit=250) or []
        if not items:
            self.news_log_browser.setPlainText("No articles yet. Advance a year to generate transit news.")
            return
        blocks = []
        for a in items:
            year = a.get('year', '')
            category = a.get('category', 'General')
            headline = a.get('headline', 'Untitled')
            body = a.get('body', '')
            blocks.append(
                f"<h3>{headline}</h3>"
                f"<p><i>{year} · {category}</i></p>"
                f"<p>{body}</p><hr/>"
            )
        self.news_log_browser.setHtml("".join(blocks))

    def _create_rules_tab(self):
        """Create a Rules tab: sidebar categories + stacked text for each ## section of RULES.md."""
        rules_tab = QWidget()
        rules_layout = QVBoxLayout()
        rules_tab.setLayout(rules_layout)

        from ruleset_loader import get_active_ruleset, read_rules_markdown
        rules_content = read_rules_markdown(get_active_ruleset())
        if self.operations and hasattr(self.operations, 'ruleset_name'):
            rules_content = read_rules_markdown(self.operations.ruleset_name)

        sections = _parse_rules_markdown_sections(rules_content)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        list_w = QListWidget()
        list_w.setMinimumWidth(160)
        list_w.setMaximumWidth(280)
        stack = QStackedWidget()
        for title, body in sections:
            browser = QTextBrowser()
            browser.setReadOnly(True)
            browser.setPlainText(body if body else '(No content in this section.)')
            stack.addWidget(browser)
            list_w.addItem(title)

        def on_section_changed(row: int):
            if 0 <= row < stack.count():
                stack.setCurrentIndex(row)

        list_w.currentRowChanged.connect(on_section_changed)
        if list_w.count() > 0:
            list_w.setCurrentRow(0)
        splitter.addWidget(list_w)
        splitter.addWidget(stack)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        rules_layout.addWidget(splitter)
        rules_btn_row = QHBoxLayout()
        edit_rules_btn = QPushButton("Edit Rules (Ruleset Editor)")
        edit_rules_btn.clicked.connect(self._open_ruleset_editor_rules_tab)
        refresh_rules_btn = QPushButton("Refresh")
        refresh_rules_btn.clicked.connect(self._refresh_rules_tab_content)
        rules_btn_row.addWidget(edit_rules_btn)
        rules_btn_row.addWidget(refresh_rules_btn)
        rules_btn_row.addStretch()
        rules_layout.addLayout(rules_btn_row)
        self._rules_tab_list = list_w
        self._rules_tab_stack = stack
        self.tabs.addTab(rules_tab, "Rules")
    
    def _create_vehicles_tab(self):
        """Create a Vehicles tab that displays a README file with vehicle details"""
        vehicles_tab = QWidget()
        vehicles_layout = QVBoxLayout()
        vehicles_tab.setLayout(vehicles_layout)
        
        vehicles_browser = QTextBrowser()
        vehicles_browser.setReadOnly(True)
        from ruleset_loader import get_active_ruleset, read_vehicles_markdown
        rs_name = getattr(self.operations, 'ruleset_name', None) if self.operations else None
        vehicles_browser.setPlainText(read_vehicles_markdown(rs_name or get_active_ruleset()))
        vehicles_layout.addWidget(vehicles_browser)
        vehicles_btn_row = QHBoxLayout()
        edit_vehicles_btn = QPushButton("Edit Vehicles (Ruleset Editor)")
        edit_vehicles_btn.clicked.connect(self._open_ruleset_editor_vehicles_tab)
        refresh_vehicles_btn = QPushButton("Refresh")
        refresh_vehicles_btn.clicked.connect(self._refresh_vehicles_tab_content)
        vehicles_btn_row.addWidget(edit_vehicles_btn)
        vehicles_btn_row.addWidget(refresh_vehicles_btn)
        vehicles_btn_row.addStretch()
        vehicles_layout.addLayout(vehicles_btn_row)
        self._vehicles_tab_browser = vehicles_browser
        self.tabs.addTab(vehicles_tab, "Vehicles")

    def _refresh_rules_tab_content(self):
        if not hasattr(self, '_rules_tab_list') or not hasattr(self, '_rules_tab_stack'):
            return
        from ruleset_loader import get_active_ruleset, read_rules_markdown
        rs = getattr(self.operations, 'ruleset_name', None) if self.operations else None
        sections = _parse_rules_markdown_sections(read_rules_markdown(rs or get_active_ruleset()))
        self._rules_tab_list.clear()
        while self._rules_tab_stack.count():
            w = self._rules_tab_stack.widget(0)
            self._rules_tab_stack.removeWidget(w)
            w.deleteLater()
        for title, body in sections:
            browser = QTextBrowser()
            browser.setReadOnly(True)
            browser.setPlainText(body if body else '(No content in this section.)')
            self._rules_tab_stack.addWidget(browser)
            self._rules_tab_list.addItem(title)
        if self._rules_tab_list.count() > 0:
            self._rules_tab_list.setCurrentRow(0)

    def _refresh_vehicles_tab_content(self):
        if not hasattr(self, '_vehicles_tab_browser'):
            return
        from ruleset_loader import get_active_ruleset, read_vehicles_markdown
        rs = getattr(self.operations, 'ruleset_name', None) if self.operations else None
        self._vehicles_tab_browser.setPlainText(read_vehicles_markdown(rs or get_active_ruleset()))

    def _on_game_settings_ruleset_changed(self, name: str):
        if not name:
            return
        from ruleset_loader import set_active_ruleset, activate_vehicle_registry_for_ruleset
        try:
            set_active_ruleset(name)
            activate_vehicle_registry_for_ruleset(name)
        except Exception:
            pass

    def _open_ruleset_editor_from_settings(self):
        dlg = RulesetEditorDialog(self)
        if dlg.exec():
            from ruleset_loader import get_active_ruleset, list_rulesets
            if hasattr(self, 'game_ruleset_combo'):
                active = get_active_ruleset()
                self.game_ruleset_combo.blockSignals(True)
                self.game_ruleset_combo.clear()
                for rs_name in list_rulesets():
                    self.game_ruleset_combo.addItem(rs_name)
                idx = self.game_ruleset_combo.findText(active)
                if idx >= 0:
                    self.game_ruleset_combo.setCurrentIndex(idx)
                self.game_ruleset_combo.blockSignals(False)

    def _open_ruleset_editor_rules_tab(self):
        dlg = RulesetEditorDialog(self, initial_tab=0)
        dlg.exec()
        self._refresh_rules_tab_content()

    def _open_ruleset_editor_vehicles_tab(self):
        dlg = RulesetEditorDialog(self, initial_tab=1)
        dlg.exec()
        self._refresh_vehicles_tab_content()

    def on_player_info_button_clicked(self):
        if self.operations is None:
            QMessageBox.information(self, "Player Info", "Game has not started yet.")
            return
        players = self.operations.get_active_players()
        if not players:
            QMessageBox.information(self, "Player Info", "No active players remaining.")
            return
        out = []
        for p in players:
            header = f"{self.operations.get_player_name(p)}: Money: ${fmt_money(self.operations.get_player_money(p))}"
            out.append(header)
            current_year = self.operations.get_year()
            line_names = self.operations.get_player_line_names(p)
            if line_names:
                out.append("  Lines:")
                for lname in line_names:
                    line = self.operations.get_map_lines().get(lname)
                    if line:
                        length = len(self.operations.get_line_route(line))
                        profit = self.operations.calc_line_profit(line, current_year)
                        mait = self.operations.calc_line_maintenance(line, current_year)
                        out.append(f"    - {lname}: points={length}, profit=${fmt_money(int(profit))}, maintenance=${fmt_money(int(mait))}")
                    else:
                        out.append(f"    - {lname}")
            else:
                out.append("  Lines: none")
            trainsets = self.operations.get_player_trainsets(p)
            if trainsets:
                out.append("  Trainsets:")
                for i, ts in enumerate(trainsets):
                    try:
                        if ts is None:
                            out.append(f"    - Trainset {i}: [None]")
                            continue
                        loco_name = self.operations.get_trainset_locomotive_name(ts)
                        cars = len(self.operations.get_trainset_cars(ts))
                        cap = 0
                        if hasattr(ts, 'get_capacity'):
                            try:
                                cap = self.operations.get_trainset_capacity(ts)
                            except Exception:
                                pass
                        mait = 0
                        try:
                            mait = self.operations.get_trainset_maintenance_costs(ts)
                        except Exception:
                            pass
                        assign = None
                        if hasattr(ts, 'get_line_assignment'):
                            try:
                                assign = self.operations.get_trainset_line_assignment(ts)
                            except Exception:
                                pass
                        out.append(f"    - Trainset {i}: loco={loco_name}, cars={cars}, cap={cap}, maintenance=${fmt_money(mait)}, assigned_to={assign}")
                    except Exception as e:
                        error_msg = f"Error: {str(e)}"
                        out.append(f"    - Trainset {i}: {error_msg}")
            else:
                out.append("  Trainsets: none")
            try:
                finances = self.operations.get_player_financial_summary(p, current_year)
                out.append("  Financial Summary:")
                out.append(f"    - Profit (lines): ${fmt_money(int(finances['profit']))}")
                out.append(f"    - Trainset maintenance: ${fmt_money(int(finances['trainset_maintenance']))}")
                out.append(f"    - Resource charges: ${fmt_money(int(finances['resource_charge']))}")
                out.append(f"    - Line maintenance: ${fmt_money(int(finances['line_maintenance']))}")
                tax_str = f"    - Taxes: wealth=${fmt_money(finances['wealth_tax'])}, property=${fmt_money(finances['property_tax'])}"
                if finances.get('income_tax', 0):
                    tax_str += f", income=${fmt_money(finances['income_tax'])}"
                out.append(tax_str)
                if finances['worker_costs'] > 0:
                    out.append(f"    - Worker costs: ${fmt_money(int(finances['worker_costs']))}")
                out.append(f"    - Net this year: ${fmt_money(int(finances['net']))}")
            except Exception as e:
                out.append(f"  Financial Summary: Error calculating finances: {str(e)}")

        QMessageBox.information(self, "Player Info", "\n".join(out))

    def _ensure_correct_player(self):
        """Ensure current_player_index is set to assigned player in networked mode."""
        if self.is_network_mode:
            self.current_player_index = self.assigned_player_id

    def on_player_changed(self):
        if self.is_network_mode:
            self.current_player_index = self.assigned_player_id
            return
        selected_name = self.player_combo.currentText()
        for idx, p in enumerate(self.operations.get_players()):
            if self.operations.get_player_name(p) == selected_name and not self.operations.is_player_eliminated(p):
                self.current_player_index = idx
                self.operations.set_current_player_index(idx)
                break
    
    def check_and_eliminate_player(self, player, balance_before=None, net_change=None):
        was_eliminated = self.operations.check_and_eliminate_player(
            player, balance_before=balance_before, net_change=net_change,
        )
        if was_eliminated:
            self._announce_player_eliminated(player)

    SNARKY_MESSAGE_TITLE = "Snarky AI-generated message"

    def _show_end_of_game_popup(self, title: str, text: str) -> None:
        """An end-of-game message as a real pop-up window (OK-only QMessageBox calls go to the
        Messages list instead: install_ok_only_popups_as_messages)."""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle(title)
        box.setText(text)
        box.setStandardButtons(QMessageBox.StandardButton.Ok)
        box.exec()

    def _show_snarky_message(self, text: str) -> None:
        """The snarky end-of-game messages (a company going bankrupt, everyone going bankrupt):
        a pop-up window titled SNARKY_MESSAGE_TITLE."""
        self._show_end_of_game_popup(self.SNARKY_MESSAGE_TITLE, text)

    def _announce_player_eliminated(self, player):
        """Message, popup and player-list update for a player who went bankrupt."""
        player_name = self.operations.get_player_name(player)
        self.add_message(f"{player_name} eliminated (bankrupt).")
        loss_message = (
            f"Well, well. {player_name} has gone broke and is out of the game. "
            "Did you think running a transit empire was going to be easy? Construction costs, maintenance, "
            "workers, lawsuits, strikes, and the occasional disaster—and you couldn't even keep the lights on. "
            "Maybe stick to Monopoly next time.\n\n"
            "You lost because you spent more than you made. Too much building, too little revenue, or one too many "
            "lawsuits and strikes. The game doesn't care how close you were—zero money means you're done. "
            "No bailout, no second chances. Consider it a lesson in fiscal responsibility.\n\n"
            "All of this player's lines and trainsets have been removed. Try not to blow it again."
        )
        if not getattr(player, 'is_ai', False):
            self._show_snarky_message(loss_message)

        self.update_player_combo()
        self._remove_eliminated_competitor_tabs()
        self._announce_winner_if_any()
        if self._is_spectating():
            # Keep watching: the remaining companies play on (an all-AI game ends its own years).
            self.add_message(self.SPECTATOR_MESSAGE)
            self._update_end_year_button_state()
            if not self.is_network_mode:
                QTimer.singleShot(200, self._maybe_auto_advance_year_if_ai)
        
        active_players = self.operations.get_active_players()
        if not active_players:
            game_over_message = (
                "Everybody's broke. All players have been eliminated—congratulations on the group failure. "
                "You had one job: run a transit system without going bankrupt. Construction, maintenance, "
                "workers, lawsuits, strikes… and not a single one of you could make it work. Impressive.\n\n"
                "You all ran out of money because none of you managed to bring in more than you spent. "
                "No bailouts here; the game doesn't reward mediocrity. Consider it a collective lesson in "
                "how not to run a railroad.\n\n"
                "No one wins. The board is reset. Maybe next time try not to burn through the cash so fast."
            )
            self._show_snarky_message(game_over_message)
        elif not self.is_network_mode:  # a networked client keeps its own seat
            current_player = self.operations.get_current_player(self.current_player_index)
            if current_player is None or current_player == player:
                
                for idx, p in enumerate(self.operations.get_players()):
                    if p == active_players[0]:
                        self.current_player_index = idx
                        break
                self.update_player_combo()
    
    def update_player_combo(self):
        if not hasattr(self, 'player_combo'):
            return
        current_text = self.player_combo.currentText() if self.player_combo.count() > 0 else None
        self.player_combo.clear()
        active_players = self.operations.get_active_players()
        player_names_list = [self.operations.get_player_name(p) for p in active_players]
        self.player_combo.addItems(player_names_list)
        if current_text and current_text in player_names_list:
            self.player_combo.setCurrentText(current_text)
        elif player_names_list:
            self.player_combo.setCurrentIndex(0)
        if self.player_combo.count() > 0:
            selected_name = self.player_combo.currentText()
            for idx, p in enumerate(self.operations.get_players()):
                if self.operations.get_player_name(p) == selected_name and not self.operations.is_player_eliminated(p):
                    self.current_player_index = idx
                    self.operations.set_current_player_index(idx)
                    break
            if active_players:
                for idx, p in enumerate(self.operations.get_players()):
                    if p == active_players[0]:
                        self.current_player_index = idx
                        break

    def on_upgrade_line_for_line(self, line, player):
        """Open upgrade dialog with this line pre-selected."""
        line_name = getattr(line, 'name', None)
        if not line_name:
            return
        current_player = self.operations.get_current_player(self.current_player_index)
        if not current_player or self.operations.get_player_id(current_player) != self.operations.get_player_id(player):
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Upgrade Line")
        dlg.setGeometry(200, 200, 400, 200)
        layout = QVBoxLayout()
        available = self.operations.get_available_line_upgrades(line)
        if not available:
            QMessageBox.information(self, "Upgrade Line", f"{line_name} cannot be upgraded at this time.")
            return
        layout.addWidget(QLabel(f"Upgrade: {line_name}"))
        overhead_chk = QCheckBox("Add Overhead Wire")
        thirdrail_chk = QCheckBox("Add Third Rail")
        busway_chk = QCheckBox("Add Separated Busway")
        busway_chk.setToolTip("Lanes of its own: its buses are no longer held up by traffic, "
                              "and up to 30 an hour can run instead of 15.")
        if 'overhead' in available:
            layout.addWidget(overhead_chk)
        if 'thirdrail' in available:
            layout.addWidget(thirdrail_chk)
        if 'busway' in available:
            layout.addWidget(busway_chk)
            layout.addWidget(QLabel("Traffic makes its buses take "
                                    f"{line.traffic('peak'):.2f}x as long in the rush hours, "
                                    f"{line.traffic('off_peak'):.2f}x off-peak. A busway ends that."))
        prices = {u: self.operations.calculate_upgrade_cost(line, [u])['cost'] for u in available}
        for box, upgrade in ((overhead_chk, 'overhead'), (thirdrail_chk, 'thirdrail'), (busway_chk, 'busway')):
            if upgrade in prices:
                box.setText(f"{box.text()}: ${fmt_money(prices[upgrade])}")
        note = QLabel("The price goes by the line's length.")
        layout.addWidget(note)
        also = self.operations.lines_upgraded_with(line)
        if also:
            also_label = QLabel(f"Also upgraded, at no extra cost, as all their track is this line's: {', '.join(also)}")
            also_label.setWordWrap(True)
            layout.addWidget(also_label)
        btn_layout = QHBoxLayout()
        ok = QPushButton("Upgrade")
        cancel = QPushButton("Cancel")
        btn_layout.addWidget(ok)
        btn_layout.addWidget(cancel)
        layout.addLayout(btn_layout)
        dlg.setLayout(layout)

        def do_upgrade():
            upgrades = []
            if overhead_chk.isChecked():
                upgrades.append('overhead')
            if thirdrail_chk.isChecked():
                upgrades.append('thirdrail')
            if busway_chk.isChecked():
                upgrades.append('busway')
            if not upgrades:
                QMessageBox.warning(dlg, "Error", "Select at least one upgrade.")
                return
            try:
                result = self.operations.submit_move(current_player, 'upgrade_line', line_name=line_name, upgrades=upgrades)
                self.check_and_eliminate_player(current_player)
                QMessageBox.information(self, "Upgraded",
                    f"Upgraded {result['line_name']}. Cost: ${fmt_money(result['cost'])}. Remaining money: ${fmt_money(result['remaining_money'])}")
                dlg.close()
                self.DisplayLinesControls(player)
            except Exception as e:
                QMessageBox.warning(dlg, "Error", str(e))

        ok.clicked.connect(do_upgrade)
        cancel.clicked.connect(dlg.close)
        dlg.exec()

    def add_year_display_to_tab(self, layout: QVBoxLayout, include_end_year_button: bool = True):
        
        year_widget_layout = QHBoxLayout()
        year_widget_layout.addStretch()
        
        if self.operations is not None:
            try:
                year_text = f"Year: {self.operations.get_year()}"
            except Exception:
                year_text = "Year: 1830"
        else:
            year_text = "Year: 1830"
        
        year_label = QLabel(year_text)
        year_label.setStyleSheet("font-weight: bold; font-size: 12pt; padding: 5px;")
        year_widget_layout.addWidget(year_label)
        
        if include_end_year_button:
            advance_year_btn = QPushButton("End Year")
            advance_year_btn.clicked.connect(self.advance_year_button_clicked)
            advance_year_btn.setMinimumWidth(100)
            advance_year_btn.setMinimumHeight(30)
            year_widget_layout.addWidget(advance_year_btn)
        
        layout.insertLayout(0, year_widget_layout)

    def update_status_bar(self):
        if self.operations is None or self.status_bar is None:
            return
        try:
            current_year = self.operations.get_year()
            if self.status_year_label:
                self.status_year_label.setText(f"Year: {current_year}")
            active_players = self.operations.get_active_players()
            for i, player in enumerate(active_players):
                if i in self.status_money_labels:
                    effective = self.operations.get_effective_player(player)
                    money = self.operations.get_player_money(effective)
                    name = self.operations.get_player_name(effective)
                    if effective is not player:
                        name = f"{self.operations.get_player_name(player)} (with {name})"
                    entry = self.status_money_labels[i]
                    color_idx = self.operations.get_player_color_index(player)
                    set_status_player_money_display(
                        entry['swatch'], entry['text'], color_idx, name, money,
                        row=entry.get('widget'),
                    )
            for i in range(len(active_players), len(self.status_money_labels)):
                if i in self.status_money_labels:
                    entry = self.status_money_labels[i]
                    set_status_player_money_display(
                        entry['swatch'], entry['text'], 0, "", "",
                        row=entry.get('widget'),
                    )
            self._compact_status_bar_height()
        except Exception:
            pass

    def _prompt_route_elevation_levels(
        self,
        segment_specs: list,
        *,
        is_bus_line: bool = False,
        parent=None,
        title: str = "Select Elevation Levels",
        initial_elevation_levels: list = None,
        invalid_segment_indices: set = None,
        upgrade_prices: dict = None,
        chosen_upgrades: list = None,
    ):
        """Prompt for one elevation per spec. Returns list or None if cancelled.

        ``upgrade_prices`` ({'overhead': price, ...}): also offers building the line with these
        upgrades; the ones ticked are put in ``chosen_upgrades`` (ticked at first if already there)."""
        from PyQt6.QtWidgets import QDialog, QVBoxLayout, QLabel, QHBoxLayout, QComboBox, QPushButton, QScrollArea, QWidget
        from operations import _LAND_SEGMENT_ELEVATIONS

        if not segment_specs:
            return []
        invalid = set(invalid_segment_indices or [])
        dlg_parent = parent if parent is not None else self
        elev_dlg = QDialog(dlg_parent)
        elev_dlg.setWindowTitle(title)
        elev_dlg.setGeometry(300, 300, 400, min(600, 180 + len(segment_specs) * 50))
        elev_layout = QVBoxLayout()
        elev_layout.addWidget(QLabel(f"Select elevation for each of {len(segment_specs)} segment(s):"))
        if invalid:
            elev_layout.addWidget(QLabel(
                "Highlighted segment(s) must follow streets at street/above-ground level. "
                + ("Use underground to tunnel off-road." if is_bus_line else
                   "Off the streets, use ground level (on land) or underground.")
            ))
        elif is_bus_line:
            elev_layout.addWidget(QLabel("Over-water segments: above-ground or underground only (default above-ground), at 5x the price and upkeep."))
        else:
            elev_layout.addWidget(QLabel(
                "Ground level can run anywhere on land: half the street price in empty country, but far\n"
                "more where many people live, plus a cost and yearly upkeep for each street it crosses."
            ))
        all_row = QHBoxLayout()
        all_row.addWidget(QLabel("Apply to all:"))
        all_combo = QComboBox()
        all_combo.addItems([e for e in _LAND_SEGMENT_ELEVATIONS if e != 'ground' or not is_bus_line])
        # Street level unless a segment needs otherwise (each segment below starts at the level it
        # needs: street on the streets, above ground over water, ground or underground off the streets).
        all_combo.setCurrentText('street')
        all_row.addWidget(all_combo)
        elevation_combos = []

        def apply_all():
            choice = all_combo.currentText()
            for combo in elevation_combos:
                idx = combo.findText(choice)
                if idx >= 0:
                    combo.setCurrentIndex(idx)

        apply_btn = QPushButton("Apply")
        apply_btn.clicked.connect(apply_all)
        all_row.addWidget(apply_btn)
        all_row.addStretch()
        elev_layout.addLayout(all_row)

        elev_scroll = QScrollArea()
        elev_scroll.setWidgetResizable(True)
        elev_widget = QWidget()
        elev_widget_layout = QVBoxLayout()
        elev_widget.setLayout(elev_widget_layout)
        elev_scroll.setWidget(elev_widget)
        elev_layout.addWidget(elev_scroll)

        # Only levels the route would be accepted at: a land segment off the streets cannot be set
        # to a street-aligned level (street / above ground), one over water not to street level.
        route = [segment_specs[0]['p1']] + [spec['p2'] for spec in segment_specs]
        consecutive = all(
            tuple(segment_specs[k]['p2']) == tuple(segment_specs[k + 1]['p1'])
            for k in range(len(segment_specs) - 1)
        )
        if consecutive:
            route_options = self.operations.get_route_segment_elevation_options(route, is_bus_line=is_bus_line)
        else:  # (separate segments: each judged on its own)
            route_options = [
                self.operations.get_route_segment_elevation_options([spec['p1'], spec['p2']], is_bus_line=is_bus_line)[0]
                for spec in segment_specs
            ]
        for i, spec in enumerate(segment_specs):
            label_text = spec['label']
            choices, default = route_options[i]
            if i in invalid or choices == ['underground']:
                label_text += (" — off the streets: ground or underground (or reroute along streets)" if 'ground' in choices
                               else " — off the streets: underground only (or reroute along streets)")
            elev_widget_layout.addWidget(QLabel(label_text))
            combo = QComboBox()
            combo.addItems(choices)
            initial = None
            if initial_elevation_levels and i < len(initial_elevation_levels):
                initial = initial_elevation_levels[i]
            if initial and initial in choices:
                combo.setCurrentText(initial)
            else:
                # The cheapest level the segment allows.
                combo.setCurrentText(default if default in choices else choices[0])
            elev_widget_layout.addWidget(combo)
            elevation_combos.append(combo)

        upgrade_boxes = {}
        if upgrade_prices:
            from PyQt6.QtWidgets import QCheckBox
            elev_layout.addWidget(QLabel("Build the line with (ready when it opens):"))
            names = {'overhead': "Overhead wire, for electric locomotives, trolleys and EMUs",
                     'thirdrail': "Third rail, for subway cars",
                     'busway': "Separated busway, out of the traffic"}
            for upgrade, price in upgrade_prices.items():
                box = QCheckBox(f"{names.get(upgrade, upgrade)}: +${fmt_money(price)}")
                box.setChecked(upgrade in (chosen_upgrades or ()))
                elev_layout.addWidget(box)
                upgrade_boxes[upgrade] = box

        elev_btn_layout = QHBoxLayout()
        elev_ok_btn = QPushButton("OK")
        elev_cancel_btn = QPushButton("Cancel")
        elev_ok_btn.clicked.connect(elev_dlg.accept)
        elev_cancel_btn.clicked.connect(elev_dlg.reject)
        elev_btn_layout.addWidget(elev_ok_btn)
        elev_btn_layout.addWidget(elev_cancel_btn)
        elev_layout.addLayout(elev_btn_layout)
        elev_dlg.setLayout(elev_layout)

        if elev_dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        if chosen_upgrades is not None:
            chosen_upgrades[:] = [u for u, box in upgrade_boxes.items() if box.isChecked()]
        return [combo.currentText() for combo in elevation_combos]

    def _rent_text(self, points: list, elevation_levels: list, line_name: str = None) -> str:
        """What a planned train line would pay other companies for track it is built on top of."""
        player = self._acting_player()
        rents = self.operations.planned_rents(player, points, elevation_levels, line_name)
        if not rents:
            return ''
        who = ' and '.join(f"${fmt_money(dollars)} a year to {self.operations.get_player_name(p)}" for p, dollars in rents)
        return f"It runs on top of another company's track, so each train on it will pay rent there instead of upkeep: about {who}. "

    @staticmethod
    def _own_track_text(cost_info: dict) -> str:
        own = float(cost_info.get('own_track_length') or 0)
        return f"{own:.2f} units run on track you already own, at no cost. " if own >= 0.005 else ''

    @staticmethod
    def _ground_crossings_text(cost_info: dict) -> str:
        count = len(cost_info.get('ground_crossings') or [])
        if not count:
            return ''
        return (f"That includes ${fmt_money(cost_info['crossing_cost'])} for {count} street crossing{'s' * (count > 1)} "
                f"at ground level, which will also add ${fmt_money(cost_info['crossing_upkeep'])} a year in upkeep. ")

    def _is_street_elevation_validation_error(self, error_message: str) -> bool:
        msg = (error_message or '').lower()
        return (
            'not on a road' in msg
            or 'follow streets' in msg
            or 'street network' in msg
            or 'leaves the street' in msg
        )

    def _human_create_line_with_elevation_prompt(
        self,
        line_name: str,
        points: list,
        player,
        *,
        is_ferry_line: bool = False,
        is_bus_line: bool = False,
        commuter_rail: bool = False,
        parent=None,
    ):
        """Prompt elevations and create a line; preserve per-segment choices on street errors."""
        from PyQt6.QtWidgets import QMessageBox

        dlg_parent = parent if parent is not None else self
        initial_elevations = None
        invalid_indices = set()
        ops = self.operations
        import math
        length = sum(math.dist(a, b) for a, b in zip(points, points[1:]))
        upgrade_prices = {u: ops.line_upgrade_price(length, [u])
                          for u in ops.new_line_upgrades(is_bus_line, is_ferry_line)}
        upgrades = []
        while True:
            if is_ferry_line:
                elevation_levels = ['water'] * (len(points) - 1)
            else:
                segment_specs = self.operations.get_line_creation_elevation_specs(points)
                elevation_levels = self._prompt_route_elevation_levels(
                    segment_specs,
                    is_bus_line=is_bus_line,
                    parent=dlg_parent,
                    initial_elevation_levels=initial_elevations,
                    invalid_segment_indices=invalid_indices or None,
                    upgrade_prices=upgrade_prices,
                    chosen_upgrades=upgrades,
                )
                if elevation_levels is None:
                    return None
            try:
                cost_info = self.operations.calculate_line_cost(
                    points,
                    list(elevation_levels),
                    is_bus_line=is_bus_line,
                    is_ferry_line=is_ferry_line,
                    player=player,
                )
            except Exception as e:
                QMessageBox.warning(dlg_parent, "Error", str(e))
                return None

            rent_text = '' if is_bus_line or is_ferry_line else self._rent_text(points, list(elevation_levels))
            reply = QMessageBox.question(
                dlg_parent, "Confirm Line Creation",
                f"Creating this line will cost ${fmt_money(cost_info['cost'] + ops.line_upgrade_price(length, upgrades))} "
                f"(distance: {cost_info['length']:.2f} units). {self._own_track_text(cost_info)}{self._ground_crossings_text(cost_info)}{rent_text}Proceed?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return None

            result = self.operations.submit_move(player, 'create_line', name=line_name, points=points, elevation_levels=list(elevation_levels),
                is_ferry_line=is_ferry_line, is_bus_line=is_bus_line, commuter_rail=commuter_rail,
                upgrades=upgrades,
            )
            if not result or result.get('success') is not False:
                return result
            error_message = result.get('error_message', 'Unknown error')
            if self._is_street_elevation_validation_error(error_message):
                invalid_indices = set(result.get('invalid_segment_indices') or [])
                initial_elevations = list(elevation_levels)
                QMessageBox.warning(dlg_parent, "Cannot Create Line", error_message)
                continue
            QMessageBox.warning(dlg_parent, "Cannot Create Line", error_message)
            return result

    def _human_extend_line_with_elevation_prompt(
        self,
        line_name: str,
        player,
        new_points: list,
        extend_from_end: bool,
        *,
        is_ferry_line: bool = False,
        is_bus_line: bool = False,
        parent=None,
    ):
        """Prompt elevations and extend a line; preserve per-segment choices on street errors."""
        from PyQt6.QtWidgets import QMessageBox

        dlg_parent = parent if parent is not None else self
        initial_elevations = None
        invalid_indices = set()
        while True:
            if is_ferry_line:
                segment_specs = self.operations.get_extension_elevation_specs(
                    line_name, new_points, extend_from_end,
                )
                elevation_levels = ['water'] * len(segment_specs)
            else:
                segment_specs = self.operations.get_extension_elevation_specs(
                    line_name, new_points, extend_from_end,
                )
                elevation_levels = self._prompt_route_elevation_levels(
                    segment_specs,
                    is_bus_line=is_bus_line,
                    parent=dlg_parent,
                    initial_elevation_levels=initial_elevations,
                    invalid_segment_indices=invalid_indices or None,
                )
                if elevation_levels is None:
                    return None
            try:
                cost_info = self.operations.calculate_extend_cost(
                    line_name, new_points, extend_from_end, list(elevation_levels),
                )
            except Exception as e:
                QMessageBox.warning(dlg_parent, "Error", str(e))
                return None

            rent_text = '' if is_bus_line or is_ferry_line else self._rent_text(
                new_points, list(elevation_levels), line_name)
            reply = QMessageBox.question(
                dlg_parent, "Confirm Line Extension",
                f"Extending this line will cost ${fmt_money(cost_info['cost'])} "
                f"(distance: {cost_info['length']:.2f} units). {self._own_track_text(cost_info)}{self._ground_crossings_text(cost_info)}{rent_text}Proceed?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return None

            result = self.operations.submit_move(player, 'extend_line', line_name=line_name, additional_points=new_points,
                extend_from_end=extend_from_end, elevation_levels=list(elevation_levels),
            )
            if not result or result.get('success') is not False:
                return result
            error_message = result.get('error_message', 'Unknown error')
            if self._is_street_elevation_validation_error(error_message):
                invalid_indices = set(result.get('invalid_segment_indices') or [])
                initial_elevations = list(elevation_levels)
                QMessageBox.warning(dlg_parent, "Cannot Extend Line", error_message)
                continue
            QMessageBox.warning(dlg_parent, "Cannot Extend Line", error_message)
            return result

    def refresh_all_displays(self):
        """Refresh all UI displays. Uses assigned_player for government when in network mode."""
        if not self.operations:
            return

        def refresh(name, *args):
            # One display failing must not leave the others (e.g. the Law tab) out of date.
            method = getattr(self, name, None)
            if method is None:
                return
            try:
                method(*args)
            except Exception:
                logger.exception("Refreshing %s failed", name)

        # Other players' controls are hidden once at the end, not after each display (each pass
        # searches every other player's tabs).
        self._strip_controls_batch = getattr(self, '_strip_controls_batch', 0) + 1
        try:
            for name in ('_update_propose_merge_action', 'DisplayMapInfo', 'DisplayMarketplaceInfo',
                         'refresh_construction_tab', 'update_status_bar',
                         'DisplayGovernmentInfo',  # all players' government tabs
                         'DisplayFinanceTab', 'DisplayAIWatchFinances'):
                refresh(name)
            for player in self.operations.get_players():
                # (lists on tabs not showing are made when their tab is opened: _refresh_opened_subtab)
                for name, tab in (('DisplayLinesControls', 'lines_tab'), ('DisplayRollingStockInfo', 'rolling_stock_tab'),
                                  ('DisplayWorkersControls', 'workers_tab'), ('DisplayLawInfo', None)):
                    if tab is None or self._list_is_showing(player, tab):
                        refresh(name, player)
        finally:
            self._strip_controls_batch -= 1
        if not self._strip_controls_batch:
            try:
                self._strip_other_player_controls()
            except Exception:
                logger.debug("could not hide other-player controls", exc_info=True)

    def _list_is_showing(self, player, tab_key: str) -> bool:
        """False when the company's tab (its key in player_tabs_dict) is hidden behind another, so
        that it will be refreshed on opening anyway."""
        d = self.player_tabs_dict.get(self.operations.get_player_id(player)) if hasattr(self, 'player_tabs_dict') else None
        tab = d.get(tab_key) if isinstance(d, dict) else None
        try:
            return tab is None or not self.isVisible() or tab.isVisible()
        except RuntimeError:
            return True

    def advance_year_button_clicked(self):
        if self.is_network_mode and self.network_client:
            ready = self._humans_to_mark_ready_on_end_year()
            if any(self.operations.human_ready_for_year_end(p) for p in ready):
                return  # already waiting for the other players
            if not ready:
                # Watching a game no human plays any more: this window ends the year.
                if not (self._is_spectating() and self._watchers_end_the_year()):
                    return
                if getattr(self, '_watcher_end_year_year', None) == self.operations.get_year():
                    return
                self._watcher_end_year_year = self.operations.get_year()
            # Grey out End Year until the server starts the next year (or turns the request down).
            for p in ready:
                self.operations.mark_human_ready_for_year_end(p)
            self._update_end_year_button_state()
            if self.status_end_year_timer_label:
                self.status_end_year_timer_label.setVisible(True)
                self.status_end_year_timer_label.setText("Waiting for the other players to end the year…")
            try:
                self.network_client.end_year()
            except Exception as e:
                for p in ready:
                    p._ready_for_end_year_year = None
                self._update_end_year_button_state()
                QMessageBox.warning(self, "Network Error", f"Failed to send end year request: {str(e)}")
                import traceback
                traceback.print_exc()
            return
        if getattr(self, '_advance_year_in_progress', False):
            return
        self._request_year_end()

    def _launch_advance_year_thread(self):
        """End-year sequence: any remaining AI turns, then advance_year_complete when all players are done."""
        if getattr(self, '_advance_year_in_progress', False):
            return
        self._advance_year_in_progress = True
        import time
        old_year = self.operations.get_year()
        if self.status_end_year_btn:
            self.status_end_year_btn.setEnabled(False)
        pending_ai = len(self.operations.get_ai_players_needing_in_year_turn())
        num_ai = sum(1 for p in self.operations.get_players()
                     if getattr(p, 'is_ai', False) and not self.operations.is_player_eliminated(p))
        last_elapsed = getattr(self, '_last_advance_year_elapsed_sec', None)
        last_num_ai = getattr(self, '_last_advance_year_num_ai', None)
        if pending_ai == 0:
            self._advance_year_estimate_sec = 5
        elif last_elapsed is not None and last_num_ai == num_ai:
            scale = pending_ai / max(1, num_ai)
            self._advance_year_estimate_sec = max(5, int(last_elapsed * scale * 1.15) + 1)
        else:
            self._advance_year_estimate_sec = max(5, pending_ai * 10 + 8)
        self._advance_year_start_time = time.time()
        if self.status_end_year_timer_label:
            self.status_end_year_timer_label.setVisible(True)
            self._update_end_year_timer_estimate()
        self._advance_year_timer = QTimer(self)
        self._advance_year_timer.timeout.connect(self._update_end_year_timer_estimate)
        self._advance_year_timer.start(1000)
        self._advance_year_thread = AdvanceYearThread(self.operations, old_year)
        self._advance_year_thread.finished_with_result.connect(self._on_advance_year_worker_finished)
        self._advance_year_thread.ai_progress.connect(self._on_ai_progress)
        self._advance_year_thread.player_year_completed.connect(self._on_ai_player_year_completed)
        if hasattr(self, 'ai_watch_text') and self.ai_watch_text:
            self.ai_watch_text.clear()
            self.ai_watch_text.append("End Year started - AI actions:")
        self._advance_year_thread.start()

    def _update_end_year_timer_estimate(self):
        """Update the end year timer label every second. Estimate adapts when taking longer than expected."""
        if not getattr(self, '_advance_year_start_time', None) or not self.status_end_year_timer_label:
            return
        import time
        elapsed = int(time.time() - self._advance_year_start_time)
        estimate = getattr(self, '_advance_year_estimate_sec', 10)
        # When elapsed exceeds estimate, extend modestly (avoids "~10s left" when 1s from done)
        if elapsed >= estimate:
            last_elapsed = getattr(self, '_last_advance_year_elapsed_sec', None)
            if last_elapsed is not None and last_elapsed > elapsed:
                # Use historical: assume similar proportion remaining
                remaining_from_last = last_elapsed - elapsed
                self._advance_year_estimate_sec = elapsed + max(2, int(remaining_from_last))
            else:
                self._advance_year_estimate_sec = elapsed + 3
            estimate = self._advance_year_estimate_sec
        remaining = max(0, estimate - elapsed)
        self.status_end_year_timer_label.setText(f"~{remaining}s left (elapsed: {elapsed}s)")
        self.status_end_year_timer_label.setToolTip("Estimated time until end year cycle completes. Updates every second.")

    def _on_advance_year_worker_finished(self, result, ai_results_list, error_occurred, error_message, ai_build_failures=None):
        if hasattr(self, '_advance_year_timer') and self._advance_year_timer:
            self._advance_year_timer.stop()
            self._advance_year_timer = None
        if self.status_end_year_timer_label:
            self.status_end_year_timer_label.setVisible(False)
            self.status_end_year_timer_label.setText("")
        # Store actual elapsed for next cycle's estimate (more accurate over time)
        if getattr(self, '_advance_year_start_time', None):
            import time
            elapsed = time.time() - self._advance_year_start_time
            num_ai = sum(1 for p in self.operations.get_players()
                         if getattr(p, 'is_ai', False) and not self.operations.is_player_eliminated(p))
            self._last_advance_year_elapsed_sec = elapsed
            self._last_advance_year_num_ai = num_ai
        self._advance_year_in_progress = False
        self._year_end_pending = False
        if self.status_end_year_btn:
            self.status_end_year_btn.setEnabled(True)
        self._update_year_end_waiting_ui()
        ai_build_failures = ai_build_failures or []
        with self._year_end_messages():
            self._show_advance_year_outcome(result, ai_results_list, error_occurred, error_message, ai_build_failures)

    def _show_advance_year_outcome(self, result, ai_results_list, error_occurred, error_message, ai_build_failures):
        if error_occurred:
            from PyQt6.QtWidgets import QMessageBox
            msg = f"Error during year advance: {error_message}"
            if ai_build_failures:
                msg += "\n\nAI build failures:\n" + "\n".join(f"• {p}: {e}" for p, e in ai_build_failures)
            QMessageBox.critical(self, "Error", msg)
            return
        if ai_build_failures:
            self._show_ai_build_failure_popup(ai_build_failures)
        self._apply_advance_year_result(result, ai_results_list)

    def _show_ai_build_failure_popup(self, ai_build_failures: list):
        """Show chat message and popup for AI build failures and debug issues."""
        from PyQt6.QtWidgets import QMessageBox
        lines = []
        for player_name, err in ai_build_failures:
            lines.append(f"• {player_name}: {err}")
            self.add_message(f"AI issue ({player_name}): {err}")
        msg = (
            "AI reported one or more issues this turn.\n\n"
            + "\n".join(lines)
            + "\n\n"
            "On OSM maps, lines must follow street polylines. "
            "Disable AI debug notifications in Game → AI settings if these alerts are not needed."
        )
        QMessageBox.warning(self, "AI Issue", msg)

    def _apply_advance_year_result(self, result, ai_results_list):
        """Apply advance year result: update UI, show dialogs. AI actions are not shown in messages."""
        if result is None:
            return
        from PyQt6.QtWidgets import QMessageBox
        new_year = result['new_year']
        self.add_message(f"Year {new_year}.")
        if self.status_year_label:
            self.status_year_label.setText(f"Year: {new_year}")
        # The finished year's riders and line profit go into the line pop-ups right away.
        self._line_popup_snapshot = None
        try:
            self._refresh_map_overlays()
        except Exception as e:
            logger.debug("Map refresh after the year end failed: %s", e)

        ai_auto_advancing = self._is_current_player_ai()

        if result['strike_warnings']:
            strike_warnings = [w['message'] for w in result['strike_warnings']]
            for warning in strike_warnings:   # one message (one row) each
                self.add_message("Strike warning: " + warning)
            if not ai_auto_advancing:
                QMessageBox.warning(self, "Strike Warning", "⚠️ WORKERS THREATENING TO STRIKE ⚠️\n\n" + "\n\n".join(strike_warnings))

        # Each company's trains that need the workshop this year (people's companies are told).
        try:
            ai_ids = {self.operations.get_player_id(p) for p in self.operations.get_players() if getattr(p, 'is_ai', False)}
        except Exception:
            ai_ids = set()
        for entry in result.get('train_maintenance') or []:
            if entry.get('player_id') in ai_ids:
                continue
            age = entry.get('age')
            aged = f" ({age} years old)" if age is not None else ""
            repair = int(entry.get('repair', 0) or 0)
            bill = f" Repairs to the old train cost ${repair:,}." if repair > 0 else ""
            if entry.get('replacement'):
                self.add_message(f"Maintenance: {entry.get('player')}'s {entry.get('trainset')}{aged} broke down "
                                 f"on {entry.get('line')}: a spare {entry.get('replacement')} took its place, and "
                                 f"the broken train is in the workshop this year, then spare.{bill}")
            else:
                self.add_message(f"Maintenance: {entry.get('player')}'s {entry.get('trainset')}{aged} on "
                                 f"{entry.get('line')} is in the workshop and will not run this year.{bill}")
        for entry in result.get('old_train_suits') or []:
            if entry.get('player_id') in ai_ids:
                continue
            self.add_message(f"Lawsuit: the {entry.get('agency')} sued {entry.get('player')} over its "
                             f"{entry.get('age')}-year-old {entry.get('trainset')} on {entry.get('line')}; "
                             f"damages ${int(entry.get('damages', 0) or 0):,}. Old trains wear out: "
                             f"replace them.")

        if result.get('natural_disaster_info'):
            disaster_info = result['natural_disaster_info']
            kind = "DISASTER" if disaster_info.get('rare') else "NATURAL DISASTER"
            msg = f"⚠️ {kind}: {disaster_info['name']} ⚠️\n\n{disaster_info['description']}"
            if disaster_info.get('place'):
                msg += f"\nWhere: {disaster_info['place']}"
            msg += f"\n\nEffects:"
            if disaster_info.get('people_lost', 0) > 0:
                msg += f"\n- {disaster_info['people_lost']:,} people left the area"
            if disaster_info.get('damage_percent', 0) > 0:
                msg += f"\n- {disaster_info['damage_percent']:.0f}% of infrastructure damaged"
            if disaster_info.get('population_reduction', 0) > 0:
                msg += f"\n- {disaster_info['population_reduction']:.1f}% of the population lost this year (less in the years after)"
            if disaster_info['profit_reduction'] > 0:
                msg += f"\n- {disaster_info['profit_reduction']:.0f}% profit reduction this year (effects last {disaster_info['recovery_years']} year(s))"
            
            
            damaged_lines = disaster_info.get('damaged_lines', [])
            damaged_stations = disaster_info.get('damaged_stations', [])
            if damaged_lines:
                msg += f"\n\nDamaged Lines: {', '.join(damaged_lines[:5])}"
                if len(damaged_lines) > 5:
                    msg += f" (and {len(damaged_lines) - 5} more)"
            if damaged_stations:
                msg += f"\nDamaged Stations: {len(damaged_stations)} station(s)"
            
            where = f" ({disaster_info['place']})" if disaster_info.get('place') else ""
            self.add_message(f"{'Disaster' if disaster_info.get('rare') else 'Natural disaster'}: "
                             f"{disaster_info['name']}{where}.")
            # AI Watch: show when an AI was negatively affected
            if damaged_lines or damaged_stations:
                map_lines = self.operations.get_map_lines()
                ai_affected = set()
                for line_name in damaged_lines:
                    line = map_lines.get(line_name)
                    if line:
                        owner = self.operations.get_line_owner(line)
                        if owner and getattr(owner, 'is_ai', False):
                            ai_affected.add(owner.get_name())
                if ai_affected and hasattr(self, 'ai_watch_text') and self.ai_watch_text:
                    for pname in ai_affected:
                        lines_str = ', '.join(damaged_lines[:3]) + ('...' if len(damaged_lines) > 3 else '')
                        self.ai_watch_text.append(f"{pname} (AI): Natural disaster damaged lines: {lines_str}")
            if not ai_auto_advancing:
                QMessageBox.warning(self, "Natural Disaster", msg)

        war_ev = result.get('war_events') or {}
        if war_ev.get('war_started'):
            self.add_message("War declared: new worker hires cost more until the conflict ends.")
            if not ai_auto_advancing:
                QMessageBox.warning(
                    self, "War Declared",
                    "A major conflict has begun.\n\n"
                    "Hiring additional workers is more expensive while the war lasts. "
                    "Draft events can remove workers; companies with less government favor are hit harder.",
                )
        if war_ev.get('war_ended'):
            self.add_message("War ended: labor pressure on new hires eases.")
            if not ai_auto_advancing:
                QMessageBox.information(self, "War Ended", "The conflict has ended. Worker hire costs return to normal.")
        draft_lines = []
        for d in war_ev.get('drafts', []) or []:
            pname = d.get('player_name', 'Operator')
            n = int(d.get('count', 0) or 0)
            if n > 0:
                self.add_message(f"Draft call-up: {pname} lost {n} worker(s).")
                draft_lines.append(f"• {pname}: lost {n} worker(s)")
        if draft_lines and not ai_auto_advancing:
            QMessageBox.information(
                self, "Worker Draft",
                "Wartime manpower demands affected operators:\n\n" + "\n".join(draft_lines),
            )

        if result['lawsuit_result']:
            lawsuit = result['lawsuit_result']
            outcome = "agency won" if lawsuit['agency_won'] else f"{lawsuit['player']} won"
            self.add_message(f"Lawsuit: {lawsuit['agency']} vs {lawsuit['player']} - {outcome}.")
            if not ai_auto_advancing:
                if lawsuit['agency_won']:
                    QMessageBox.warning(self, "Agency Lawsuit", f"{lawsuit['agency']} sued {lawsuit['player']} for {lawsuit['excuse']}! The agency won. {lawsuit['player']} lost ${fmt_money(lawsuit['penalty'])}.")
                else:
                    QMessageBox.information(self, "Agency Lawsuit", f"{lawsuit['agency']} sued {lawsuit['player']} for {lawsuit['excuse']}. {lawsuit['player']} won.")

        suit = result.get('leader_lawsuit_result')
        if suit:
            if suit.get('agency_won'):
                text = (f"The {suit['agency']} sued {suit['player']}, the company that is winning, and won: "
                        f"{suit['player']} paid ${int(suit.get('penalty', 0) or 0):,}.")
            else:
                text = f"The {suit['agency']} sued {suit['player']}, the company that is winning, and lost."
            self.add_message(text)
            if not ai_auto_advancing:
                QMessageBox.information(self, "Neighborhood Association", text)

        for event in result.get('newly_triggered_events', []):
            self.add_message(f"Event: {event.name} ({event.year}).")
        if result.get('newly_triggered_events') and not ai_auto_advancing:
            msg = "\n\n".join(f"• {e.name} ({e.year})\n{e.description}" for e in result['newly_triggered_events'])
            QMessageBox.information(self, "Historical Event", msg)

        for name, _ in sorted(result.get('newly_available_vehicles', []), key=lambda x: x[1]):
            self.add_message(f"New vehicle: {name}.")
        if result.get('newly_available_vehicles') and not ai_auto_advancing:
            msg = "\n".join(f"• {n} (discovered {y})" for n, y in sorted(result['newly_available_vehicles'], key=lambda x: x[1]))
            QMessageBox.information(self, "Technology Breakthrough", msg)

        if result.get('new_ai_spawned'):
            spawn_info = result['new_ai_spawned']
            name = spawn_info.get('name', 'New Transit Co')
            self.add_message(f"A new company, {name}, has entered the market!")
            if not ai_auto_advancing:
                QMessageBox.information(self, "New Competitor", f"A new transit company, {name}, has entered the market with ${spawn_info.get('money', 0):,} in capital.")

        # Show last turn's headlines in the message feed, then this turn's generated headlines.
        prev_year = int(new_year) - 1
        try:
            prev_items = self.operations.get_news_log(limit=250) if hasattr(self.operations, 'get_news_log') else []
        except Exception:
            prev_items = []
        prev_headlines = []
        for a in (prev_items or []):
            ay = a.get('year')
            if ay == prev_year:
                prev_headlines.append(a.get('headline', 'News'))
        # (News headlines are in the News Log tab, not the Messages list.)
        self._refresh_news_log_tab()

        for seizure in result.get('loan_seizures', []):
            who = self.operations.get_player_name(seizure['player'])
            items = ', '.join(seizure['seized']) or 'nothing of value'
            import loans as _loans
            msg = (f"{who} stayed in debt too long: the {_loans.bank_name(self.operations)} seized {items}. "
                   f"{who} will not be offered loans again.")
            self.add_message(msg)
            if not getattr(seizure['player'], 'is_ai', False) and not ai_auto_advancing:
                QMessageBox.warning(self, "Assets Seized", msg)

        for acquirer, target in result.get('ai_ai_merges', []):
            if self.operations.is_player_eliminated(acquirer) or self.operations.is_player_eliminated(target):
                continue
            acquirer_name = self.operations.get_player_name(acquirer)
            target_name = self.operations.get_player_name(target)
            self.add_message(f"{acquirer_name} merged with {target_name}. {target_name} has been absorbed.")

        from game_presets import ANTI_TRANSIT_PARTY_NAME
        for suit in (result.get('anti_transit_party') or {}).get('lawsuits', []) or []:
            if suit.get('party_won'):
                self.add_message(f"The {ANTI_TRANSIT_PARTY_NAME} sued {suit.get('player')} and won "
                                 f"${int(suit.get('damages', 0)):,} in damages.")
            else:
                self.add_message(f"The {ANTI_TRANSIT_PARTY_NAME} sued {suit.get('player')} and lost "
                                 f"(it pays ${int(suit.get('reparations', 0)):,} in reparations).")
        party_report = result.get('anti_transit_party') or {}
        for law in party_report.get('laws', []) or []:
            if law.get('passed'):
                self.add_message(f"The {ANTI_TRANSIT_PARTY_NAME}'s bill for {law.get('label')} against "
                                 f"{law.get('player')} passed. {law.get('message', '')}".strip())
            else:
                self.add_message(f"The {ANTI_TRANSIT_PARTY_NAME}'s bill for {law.get('label')} against "
                                 f"{law.get('player')} failed in Congress.")
        for law in party_report.get('laws_drafted', []) or []:
            self.add_message(f"The {ANTI_TRANSIT_PARTY_NAME} is drafting {law.get('label')} against "
                             f"{law.get('player')} (it goes to Congress next year).")
        for notif in result.get('lobby_seat_notifications', []):
            prev_owner_id = notif.get('previous_owner_id')
            lobbyist_name = notif.get('lobbyist_name', 'Unknown')
            from government import UNAFFILIATED_SEAT
            if prev_owner_id is None:
                from game_presets import ANTI_TRANSIT_PARTY_NAME
                prev_owner_name = f"the {ANTI_TRANSIT_PARTY_NAME}"
            elif prev_owner_id == UNAFFILIATED_SEAT:
                prev_owner_name = "no one (unaffiliated)"
            else:
                prev_owner_name = self.operations.get_player_name(next((p for p in self.operations.get_players() if self.operations.get_player_id(p) == prev_owner_id), None))
            if notif.get('type') == 'tiebreaker':
                msg = (f"{lobbyist_name} lobbied the tiebreaker (favorable to {prev_owner_name}). "
                       "They succeeded: it goes to them at the next election.")
            else:
                seat_idx = notif.get('seat_index', '?')
                msg = (f"{lobbyist_name} lobbied seat {seat_idx} (favorable to {prev_owner_name}). "
                       "They succeeded: it goes to them at the next election.")
            self.add_message(msg)

        for ai_player, human_player in result.get('merge_proposals', []):
            if self.operations.is_player_eliminated(ai_player) or self.operations.is_player_eliminated(human_player):
                continue
            if human_player not in self._humans_to_mark_ready_on_end_year() and self.is_network_mode:
                continue  # another player's offer
            ai_name = self.operations.get_player_name(ai_player)
            human_name = self.operations.get_player_name(human_player)
            reply = QMessageBox.question(
                self, "Merge Proposal",
                f"{ai_name} is in desperate financial straits and offers to merge with you.\n\n"
                f"You would acquire all of their lines, trainsets, workers, and remaining funds.\n"
                f"{ai_name} would be eliminated from the game.\n\n"
                f"Accept the merger?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No
            )
            if reply == QMessageBox.StandardButton.Yes:
                merge_result = self.operations.submit_move(human_player, 'merge', target=ai_player)
                if merge_result.get('success'):
                    self.add_message(f"{human_name} merged with {ai_name}. {ai_name} has been absorbed.")
                    QMessageBox.information(self, "Merger Complete", f"You have merged with {ai_name}. All their assets are now yours.")

        profit_info = "\n---Profit---\n"
        maintenance_info = "\n---Trainset Maintenance---\n"
        resource_costs_info = "\n---Train Operating Costs (fuel, crew, upkeep)---\n"
        line_maintenance_info = "\n---Line Maintenance---\n"
        tax_info = "\n---Taxes---\n"
        net_info = "\n---Net Change---\n"

        for pf in result['player_finances']:
            player = pf['player']
            if self.operations.is_player_eliminated(player):
                continue  # Skip dead players in end of year summary
            finances = pf['finances']
            
            if finances['profit']:
                profit_info += f"{self.operations.get_player_name(player)}: ${fmt_money(finances['profit'])}\n"
            if finances['trainset_maintenance']:
                maintenance_info += f"{self.operations.get_player_name(player)}: ${fmt_money(finances['trainset_maintenance'])}\n"
            if finances['resource_charge']:
                resource_costs_info += f"{self.operations.get_player_name(player)}: ${fmt_money(finances['resource_charge'])}\n"
            if finances['line_maintenance']:
                line_maintenance_info += f"{self.operations.get_player_name(player)}: ${fmt_money(finances['line_maintenance'])}\n"
            if finances['worker_costs'] > 0:
                maintenance_info += f"{self.operations.get_player_name(player)}: Worker costs=${fmt_money(finances['worker_costs'])}\n"
            tax_str = f"{self.operations.get_player_name(player)}: wealth=${fmt_money(finances['wealth_tax'])}, property=${fmt_money(finances['property_tax'])}"
            if finances.get('income_tax', 0):
                tax_str += f", income=${fmt_money(finances['income_tax'])}"
            tax_info += tax_str + "\n"
            grant = finances.get('government_grant', 0)
            if grant:
                tax_info += f"  (Gov grant: +${fmt_money(grant)})\n"
            net_val = finances['net']
            net_sign = "+" if net_val > 0 else ""
            net_info += f"{self.operations.get_player_name(player)}: {net_sign}${fmt_money(net_val)}\n"

        # advance_year_complete eliminated bankrupt players; tell everyone.
        for player in result.get('eliminated_players', []) or []:
            self._announce_player_eliminated(player)
        self._announce_winner_if_any()

        new_laws_info = ""
        new_laws = result.get('new_government_laws', [])
        if new_laws:
            law_labels = {
                'reduce_property_tax_5': 'Property tax reduction (15%) for favored player(s)',
                'reduce_property_tax_15': 'Property tax reduction (15%) for favored player(s)',
                'increase_property_tax_5': 'Property tax increase (15%) for unfavored player(s)',
                'wealth_tax_law': 'Wealth tax up 0.1 point',
                'wealth_tax_cut': 'Wealth tax down 0.1 point',
                'audit_target': 'Government audit ordered for unfavored player(s)',
                'worker_protection': 'Worker protection law: workers accept 5% more pay at least',
                'property_tax_law': 'Property tax law: property tax 2% higher for good',
                'tax_break': 'Tax break granted to favored player(s)',
            }
            lines = []
            for eff in new_laws:
                t = eff.get('type')
                label = law_labels.get(t, t or 'New law')
                if eff.get('global'):
                    label += " for every company"
                lines.append(f"• {label}")
            new_laws_info = "\n---New Government Laws---\n" + "\n".join(lines) + "\n"

        strike_info = ""
        if result['strike_messages']:
            strike_lines = []
            for sm in result['strike_messages']:
                strike_lines.append(f"{sm['player_name']}: {sm['quantity']} {sm['worker_name']}s on strike for {sm['turns_remaining']} more turn(s)! (Demanding {sm['demanded_multiplier']:.2f}x salary)")
            strike_info = "\n---Strikes---\n" + "\n".join(strike_lines) + "\n"
        strike_returns = result.get('strike_returns') or []
        if strike_returns:
            strike_info += ("\n---Strikes Over---\n" if not strike_info else "") + "\n".join(strike_returns) + "\n"
            for line_text in strike_returns:
                self.add_message(line_text)
        
        
        info = "\n".join([f"{self.operations.get_player_name(p)}: Money: ${fmt_money(self.operations.get_player_money(p))}" for p in result['active_players']])
        
        # Every line whose trains were too full to take everyone this year.
        full_info = ""
        turned_away = result.get('turned_away_riders') or {}
        if turned_away:
            map_lines = self.operations.get_map_lines()
            full_lines = []
            for line_name, count in sorted(turned_away.items(), key=lambda kv: -kv[1]):
                line_obj = map_lines.get(line_name)
                owner = self.operations.get_line_owner(line_obj) if line_obj is not None else None
                owner_name = self.operations.get_player_name(owner) if owner is not None else "?"
                shown = self.operations.displayed_riders(count)
                text = f"{line_name} ({owner_name}) was full and turned away {shown:,} riders"
                full_lines.append(text)
                self.add_message(f"Year {new_year}: {text}.")
            full_info = "\n---Full Trains (riders turned away)---\n" + "\n".join(full_lines) + "\n"
        # Every line so crowded that riders stayed away (more than CROWDING_COMFORT_LOAD full).
        crowded = result.get('crowded_riders') or {}
        if crowded:
            map_lines = self.operations.get_map_lines()
            crowded_lines = []
            for line_name, count in sorted(crowded.items(), key=lambda kv: -kv[1]):
                line_obj = map_lines.get(line_name)
                owner = self.operations.get_line_owner(line_obj) if line_obj is not None else None
                owner_name = self.operations.get_player_name(owner) if owner is not None else "?"
                shown = self.operations.displayed_riders(count)
                crowded_lines.append(f"{line_name} ({owner_name}) was so crowded {shown:,} riders stayed away")
            full_info += "\n---Crowded Trains (riders put off)---\n" + "\n".join(crowded_lines) + "\n"

        summary = profit_info + maintenance_info + resource_costs_info + line_maintenance_info + tax_info + net_info + new_laws_info + strike_info + full_info + "\n" + info
        self.add_message(f"Year {new_year}: {info}")
        # Defer End of Year Summary dialog so status bar, button, and refresh complete first (feels faster)
        if not ai_auto_advancing:
            def show_summary(s=summary):
                with self._year_end_messages():
                    QMessageBox.information(self, "End of Year Summary", s)
            QTimer.singleShot(50, show_summary)

        # Update status bar immediately so year/money show right away
        if hasattr(self, 'update_status_bar'):
            self.update_status_bar()
        self.prune_and_refresh_messages()
        # Defer heavy refresh (DisplayMapInfo, DisplayGovernmentInfo, etc.) so End Year
        # button re-enables immediately; full refresh runs in next event loop tick.
        QTimer.singleShot(0, self._deferred_refresh_after_advance_year)
        # Defer auto-save so it doesn't block; runs after UI updates (the server keeps networked games)
        if not self.is_network_mode:
            QTimer.singleShot(100, lambda ny=new_year: self._deferred_auto_save(ny))

        QTimer.singleShot(50, self._start_background_ai_in_year_turns)
        QTimer.singleShot(100, self._maybe_auto_advance_year_if_ai)

    def _deferred_refresh_after_advance_year(self):
        """Run refresh_all_displays in next event loop tick so End Year button re-enables first."""
        self._sync_missing_competitor_tabs_from_operations()
        self.refresh_all_displays()
    
    def _deferred_auto_save(self, current_year: int):
        """Wrapper for auto-save when deferred via QTimer (captures current_year in closure)."""
        try:
            self._auto_save_game(current_year)
        except Exception as e:
            logger.warning("Auto-save failed: %s", e)

    def _auto_save_game(self, current_year: int):
        
        if not self.operations:
            return
        
        
        save_dir = SAVEGAMES_DIR
        save_dir.mkdir(parents=True, exist_ok=True)
        
        
        save_name = f"autosave_{current_year}"
        save_path = save_dir / f"{save_name}.pkl"
        
        try:
            
            game = self.operations.get_game_for_save()
            
            
            save_data = {
                'game': game,
                'current_player_index': self.current_player_index,
            }
            
            
            with open(save_path, 'wb') as f:
                pickle.dump(save_data, f)
        except Exception as e:
            
            logger.warning("Auto-save failed: %s", e)
    
    def on_save_game_clicked(self):
        
        if not self.operations:
            QMessageBox.warning(self, "No Game", "No game is currently running.")
            return
        
        
        save_name, ok = QInputDialog.getText(self, "Save Game", "Enter save game name:")
        if not ok or not save_name:
            return
        
        
        save_name = "".join(c for c in save_name if c.isalnum() or c in (' ', '-', '_')).strip()
        if not save_name:
            QMessageBox.warning(self, "Invalid Name", "Save game name cannot be empty.")
            return
        
        
        save_dir = SAVEGAMES_DIR
        save_dir.mkdir(parents=True, exist_ok=True)
        save_path = save_dir / f"{save_name}.pkl"
        
        try:
            game = self.operations.get_game_for_save()
            
            
            save_data = {
                'game': game,
                'current_player_index': self.current_player_index,
            }
            
            
            with open(save_path, 'wb') as f:
                pickle.dump(save_data, f)
            
            QMessageBox.information(self, "Game Saved", f"Game saved successfully as '{save_name}'.")
            return True
        except Exception as e:
            QMessageBox.warning(self, "Save Error", f"Failed to save game: {str(e)}")
            return False
    
    def on_end_game_clicked(self):
        
        if not self.operations:
            
            self._return_to_game_tab()
            return
        
        
        reply = QMessageBox.question(self, "End Game", 
            "Would you like to save the game before ending?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel)
        
        if reply == QMessageBox.StandardButton.Cancel:
            return  
        
        if reply == QMessageBox.StandardButton.Yes:
            
            saved = self.on_save_game_clicked()
            if not saved:
                
                confirm = QMessageBox.question(self, "Confirm End Game",
                    "Save was cancelled or failed. Do you still want to end the game?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
                if confirm == QMessageBox.StandardButton.No:
                    return
        
        if getattr(self, 'is_network_mode', False):
            self._cleanup_network()
            self._exit_to_main_menu(skip_confirm=True)
            return
        
        self._return_to_game_tab()
    
    def _return_to_game_tab(self):
        self._park_status_bar()
        while self.tabs.count() > 0:
            self.tabs.removeTab(0)
        
        
        self.game_tab = QWidget()
        self.game_layout = QVBoxLayout()
        self.game_tab.setLayout(self.game_layout)
        self.tabs.addTab(self.game_tab, "Game")
        
        
        self.layout = self.game_layout
        
        
        self.SetupGameTab()
        
        
        if self.operations is not None:
            del self.operations
        self.operations = None
        if hasattr(self, 'game_open_news_log_action'):
            self.game_open_news_log_action.setEnabled(False)
        if hasattr(self, 'game_open_ai_watch_action'):
            self.game_open_ai_watch_action.setEnabled(False)
        
        self.current_player_index = 0
        
        
        self.info_tab = None
        self.info_layout = None
        self.marketplace_tab = None
        self.marketplace_layout = None
    
    def on_load_game_clicked(self):
        
        
        save_dir = SAVEGAMES_DIR
        save_dir.mkdir(parents=True, exist_ok=True)
        
        
        save_files = list(save_dir.glob("*.pkl"))
        if not save_files:
            QMessageBox.information(self, "No Saves", "No save games found.")
            return
        
        
        dlg = QDialog(self)
        dlg.setWindowTitle("Load Game")
        dlg.setGeometry(200, 200, 400, 300)
        layout = QVBoxLayout()
        
        layout.addWidget(QLabel("Select save game to load:"))
        save_combo = QComboBox()
        
        for save_file in sorted(save_files):
            save_combo.addItem(save_file.stem, save_file)
        layout.addWidget(save_combo)
        
        btn_layout = QHBoxLayout()
        load_btn = QPushButton("Load")
        cancel_btn = QPushButton("Cancel")
        btn_layout.addWidget(load_btn)
        btn_layout.addWidget(cancel_btn)
        layout.addLayout(btn_layout)
        
        dlg.setLayout(layout)
        
        def do_load():
            selected_file = save_combo.currentData()
            if not selected_file:
                QMessageBox.warning(dlg, "Error", "Please select a save game.")
                return
            
            try:
                
                with open(selected_file, 'rb') as f:
                    save_data = pickle.load(f)
                
                game = save_data['game']
                current_player_index = save_data.get('current_player_index', 0)
                
                
                self.operations = Operations([])
                self.operations.set_game_from_load(game)
                from inflation_utils import set_inflation_rate_multiplier
                set_inflation_rate_multiplier(getattr(game, 'inflation_rate', 1.0))
                self.ai_watch_enabled = False  # Loaded games: AI Watch not enabled (wasn't set before start)
                self.current_player_index = current_player_index
                self.operations.set_current_player_index(current_player_index)
                
                if self.status_bar is None:
                    self._attach_game_status_bar(self.centralWidget().layout())
                
                try:
                    self.tabs.removeTab(0)
                except Exception:
                    pass
                
                # (as in a new game: the other companies' tabs are for viewing only)
                people = [self.operations.get_player_id(p) for p in self.operations.get_players()
                          if not getattr(p, 'is_ai', False)]
                self._setup_game_tabs(initial_player_index=current_player_index if current_player_index in people
                                      or not people else people[0])
                self.save_game_action.setEnabled(True)
                self.advance_year_action.setEnabled(True)
                self.refresh_displays_action.setEnabled(True)
                if hasattr(self, 'game_settings_action'):
                    self.game_settings_action.setEnabled(True)
                
                QMessageBox.information(dlg, "Game Loaded", f"Game '{save_combo.currentText()}' loaded successfully.")
                dlg.close()
                QTimer.singleShot(100, self._start_background_ai_in_year_turns)
                QTimer.singleShot(150, self._maybe_auto_advance_year_if_ai)
            except Exception as e:
                QMessageBox.warning(dlg, "Load Error", f"Failed to load game: {str(e)}")
        
        load_btn.clicked.connect(do_load)
        cancel_btn.clicked.connect(dlg.close)
        dlg.exec()
    
    def CreateTrainsetButton(self, layout=None):
        self.create_trainset_button = QPushButton("Create Trainset")
        self.create_trainset_button.clicked.connect(self.on_create_trainset_clicked)
        if layout is not None:
            layout.addWidget(self.create_trainset_button)
        elif hasattr(self, 'rolling_stock_trainsets_layout') and self.rolling_stock_trainsets_layout is not None:
            self.rolling_stock_trainsets_layout.addWidget(self.create_trainset_button)
    
    def on_create_trainset_clicked(self):
        current_player = self.operations.get_current_player(self.current_player_index)
        if not current_player:
            QMessageBox.warning(self, "No Active Players", "No active players remaining.")
            return
        locomotives = getattr(current_player, 'locomotives', [])
        railcars = getattr(current_player, 'railcars', [])
        if not locomotives:
            QMessageBox.information(self, "Create Trainset", "You have no locomotives. Buy one from the marketplace first.")
            return
        if not railcars:
            QMessageBox.information(self, "Create Trainset", "You have no railcars. Buy some from the marketplace first.")
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Create Trainset")
        dlg.setGeometry(200, 200, 500, 400)
        layout = QVBoxLayout()
        layout.addWidget(QLabel("Select Locomotive:"))
        loco_combo = QComboBox()
        for loco in locomotives:
            loco_name = getattr(loco, 'name', 'Unknown')
            loco_combo.addItem(loco_name, loco)
        layout.addWidget(loco_combo)
        layout.addWidget(QLabel("Select Railcars (hold Ctrl to select multiple):"))
        railcar_list = QListWidget()
        railcar_list.setSelectionMode(QListWidget.SelectionMode.MultiSelection)
        for car in railcars:
            car_name = getattr(car, 'name', 'Unknown')
            cap = getattr(car, 'capacity', 0)
            railcar_list.addItem(f"{car_name} (Capacity: {cap})")
        layout.addWidget(railcar_list)
        btn_layout = QHBoxLayout()
        create_btn = QPushButton("Create")
        cancel_btn = QPushButton("Cancel")
        btn_layout.addWidget(create_btn)
        btn_layout.addWidget(cancel_btn)
        layout.addLayout(btn_layout)
        dlg.setLayout(layout)
        def do_create():
            selected_loco = loco_combo.currentData()
            if not selected_loco:
                QMessageBox.warning(dlg, "Error", "Please select a locomotive.")
                return
            
            can_have_cars = getattr(selected_loco, 'can_have_railcars', True)
            selected_items = railcar_list.selectedItems()
            
            if can_have_cars:
                if not selected_items:
                    QMessageBox.warning(dlg, "Error", "Please select at least one railcar.")
                    return
                selected_cars = [railcars[railcar_list.row(item)] for item in selected_items]
            else:
                if selected_items:
                    QMessageBox.warning(dlg, "Error", f"{selected_loco.name} is a self-contained unit and cannot have railcars attached.")
                    return
                selected_cars = []
            
            try:
                self.operations.submit_move(current_player, 'assemble_trainset', locomotive=selected_loco, railcars=selected_cars)
                self.add_message("Trainset created successfully.")
                QMessageBox.information(dlg, "Trainset Created", "Trainset created successfully!")
                dlg.close()
                self._refresh_assets_now('DisplayRollingStockInfo', current_player)
            except Exception as e:
                QMessageBox.warning(dlg, "Error", str(e))
        create_btn.clicked.connect(do_create)
        cancel_btn.clicked.connect(dlg.close)
        dlg.exec()

    def AddRailcarButton(self, layout=None):
        self.add_railcar_button = QPushButton("Add Railcar to Trainset")
        self.add_railcar_button.clicked.connect(self.on_add_railcar_clicked)
        if layout is not None:
            layout.addWidget(self.add_railcar_button)
        elif hasattr(self, 'rolling_stock_trainsets_layout') and self.rolling_stock_trainsets_layout is not None:
            self.rolling_stock_trainsets_layout.addWidget(self.add_railcar_button)
    
    def SellTrainsetButton(self, layout=None):
        self.sell_trainset_button = QPushButton("Sell Trainset to Marketplace")
        self.sell_trainset_button.clicked.connect(self.on_sell_trainset_clicked)
        if layout is not None:
            layout.addWidget(self.sell_trainset_button)
        elif hasattr(self, 'rolling_stock_trainsets_layout') and self.rolling_stock_trainsets_layout is not None:
            self.rolling_stock_trainsets_layout.addWidget(self.sell_trainset_button)
    
    def SellToHistoricalSocietyButton(self, layout=None):
        self.sell_historical_button = QPushButton("Sell to Historical Society")
        self.sell_historical_button.clicked.connect(self.on_sell_to_historical_society_clicked)
        if layout is not None:
            layout.addWidget(self.sell_historical_button)
        elif hasattr(self, 'rolling_stock_trainsets_layout') and self.rolling_stock_trainsets_layout is not None:
            self.rolling_stock_trainsets_layout.addWidget(self.sell_historical_button)

    def AssembleTrainsetButton(self, layout=None):
        self.assemble_trainset_button = QPushButton("Assemble Trainset")
        self.assemble_trainset_button.clicked.connect(self.on_assemble_trainset_clicked)
        if layout is not None:
            layout.addWidget(self.assemble_trainset_button)
        elif hasattr(self, 'rolling_stock_trainsets_layout') and self.rolling_stock_trainsets_layout is not None:
            self.rolling_stock_trainsets_layout.addWidget(self.assemble_trainset_button)

    def UnassignTrainsetButton(self, layout=None):
        self.unassign_trainset_button = QPushButton("Unassign Trainset from Line")
        self.unassign_trainset_button.clicked.connect(self.on_unassign_trainset_clicked)
        if layout is not None:
            layout.addWidget(self.unassign_trainset_button)
        elif hasattr(self, 'lines_layout') and self.lines_layout:
            self.lines_layout.addWidget(self.unassign_trainset_button)
        else:
            if hasattr(self, 'info_layout') and self.info_layout:
                self.info_layout.addWidget(self.unassign_trainset_button)
    
    def _add_marketplace_quantity_buy(self, item_layout, sale_items: list, total_qty: int) -> None:
        """Quantity box + Buy button for one rolling-stock listing (any number up to the stock)."""
        qty_spin = QSpinBox()
        qty_spin.setMinimum(1)
        qty_spin.setMaximum(max(1, int(total_qty)))
        qty_spin.setValue(1)
        qty_spin.setToolTip("How many to buy (each unit is bought at the price shown when it is bought)")
        buy_button = QPushButton("Buy")
        buy_button.clicked.connect(
            lambda checked=False, items=list(sale_items), spin=qty_spin: self.buy_marketplace_quantity(items, spin.value())
        )
        item_layout.addWidget(QLabel("Qty:"))
        item_layout.addWidget(qty_spin)
        item_layout.addWidget(buy_button)

    def buy_marketplace_quantity(self, sale_items: list, quantity: int) -> None:
        """Buy ``quantity`` units from a group of identical listings, then refresh once."""
        quantity = max(1, int(quantity or 1))
        if quantity == 1:
            first = next((si for si in sale_items if si.get_quantity_available() > 0), sale_items[0])
            from vehicle import Trainset
            buy_one = self.buy_trainset_from_marketplace if isinstance(first.get_item(), Trainset) else self.buy_vehicle_from_marketplace
            for _ in range(quantity):
                buy_one(first)
            return
        self._ensure_correct_player()
        current_player = self.operations.get_current_player(self.current_player_index)
        if not current_player:
            QMessageBox.warning(self, "No Active Players", "No active players remaining.")
            return
        current_year = self.operations.get_year()
        # Multiple units: one size (cars per unit) for all of them.
        from vehicle import is_multiple_unit
        unit_size = None
        if is_multiple_unit(sale_items[0].get_item()):
            from qt_auxilliary import ask_multiple_unit_size
            unit_size = ask_multiple_unit_size(self, self.operations, sale_items[0], current_player, current_year)
            if unit_size is None:
                return
        bought = []
        error = None
        for _ in range(quantity):
            sale_item = next((si for si in sale_items if si.get_quantity_available() > 0), None)
            if sale_item is None:
                error = "No more units are available."
                break
            try:
                bought.append(self.operations.submit_move(current_player, 'buy_vehicle', sale_item=sale_item, unit_size=unit_size))
            except ValueError as e:
                error = str(e)
                break
        if bought:
            from vehicle import Railcar
            self.DisplayMarketplaceInfo()
            self.update_status_bar()
            if any(isinstance(r.get('item'), Railcar) for r in bought):
                self._refresh_assets_now('DisplayRailcarsInfo', current_player)
            self._refresh_assets_now('DisplayRollingStockInfo', current_player)
            self.check_and_eliminate_player(current_player)
            total = sum(int(r.get('price') or 0) for r in bought)
            name = bought[0].get('item_name') or 'item'
            self.add_message(f"Purchased {len(bought)} × {name} for ${fmt_money(total)}.")
            msg = f"Bought {len(bought)} of {quantity} × {name} for ${fmt_money(total)} in total."
            if error:
                msg += f"\n\nStopped: {error}"
            QMessageBox.information(self, "Purchase Complete", msg)
        elif error:
            QMessageBox.warning(self, "Purchase Failed", error)

    def _add_favorite_trainsets(self, layout, player) -> None:
        """'Favorite Trainsets' in the marketplace's Trainsets tab: every kind of trainset the
        company owns, to buy another copy of, assembled, while the marketplace has the parts."""
        heading = QLabel("Favorite Trainsets:")
        heading.setToolTip("The kinds of trainset you own. A new copy is bought already assembled, "
                           "from the locomotives and railcars in the marketplace.")
        layout.addWidget(heading)
        favorites = self.operations.get_favorite_trainsets(player)
        if not favorites:
            layout.addWidget(QLabel("None yet: every kind of trainset you own is listed here"))
        for favorite in favorites:
            cars = ' + '.join(f"{n} × {name}" for name, n in favorite['cars'])
            text = (f"• {favorite['locomotive_name']}{' + ' + cars if cars else ''} "
                    f"(cap={favorite['capacity']}, you own {favorite['owned']}): ")
            if favorite['missing']:
                text += f"not in stock (needs {favorite['missing']})"
            else:
                text += f"${fmt_money(favorite['price'])} (Qty: {favorite['available']})"
            label = QLabel(text)
            label.setTextFormat(Qt.TextFormat.PlainText)
            row = QHBoxLayout()
            row.addWidget(label)
            if not favorite['missing']:
                qty_spin = QSpinBox()
                qty_spin.setRange(1, max(1, favorite['available']))
                qty_spin.setToolTip("How many to buy (the price goes up as the marketplace's stock goes down)")
                buy_button = QPushButton("Buy")
                buy_button.clicked.connect(
                    lambda _=False, kind=favorite['type'], spin=qty_spin: self.buy_favorite_trainsets(kind, spin.value()))
                row.addWidget(QLabel("Qty:"))
                row.addWidget(qty_spin)
                row.addWidget(buy_button)
            row.addStretch()
            row_widget = QWidget()
            row_widget.setLayout(row)
            layout.addWidget(row_widget)

    def buy_favorite_trainsets(self, kind: tuple, quantity: int) -> None:
        """Buy ``quantity`` new copies of a kind of trainset the company owns."""
        self._ensure_correct_player()
        player = self.operations.get_current_player(self.current_player_index)
        if not player:
            QMessageBox.warning(self, "No Active Players", "No active players remaining.")
            return
        bought = []
        error = None
        for _ in range(max(1, int(quantity))):
            owned = next((f['trainset'] for f in self.operations.get_favorite_trainsets(player) if f['type'] == kind), None)
            if owned is None:
                error = "You no longer own a trainset of this kind."
                break
            try:
                bought.append(self.operations.submit_move(player, 'buy_favorite_trainset', trainset=owned))
            except ValueError as e:
                error = str(e)
                break
        self.DisplayMarketplaceInfo()
        if not bought:
            QMessageBox.warning(self, "Purchase Failed", error)
            return
        self.update_status_bar()
        self._refresh_assets_now('DisplayRollingStockInfo', player)
        self.check_and_eliminate_player(player)
        total = fmt_money(sum(b['price'] for b in bought))
        name = f"{kind[0]} trainset" + (f" ({len(kind[1])} cars)" if kind[1] else "")
        self.add_message(f"Purchased {len(bought)} × {name} for ${total}.")
        text = f"Bought {len(bought)} × {name} for ${total}, assembled and ready to assign to a line."
        if error:
            text += f"\n\nStopped after {len(bought)} of {quantity}: {error}"
        QMessageBox.information(self, "Trainsets Purchased", text)

    def buy_trainset_from_marketplace(self, sale_item):
        self._ensure_correct_player()
        current_player = self.operations.get_current_player(self.current_player_index)
        if not current_player:
            QMessageBox.warning(self, "No Active Players", "No active players remaining.")
            return
        
        current_year = self.operations.get_year()
        try:
            result = self.operations.submit_move(current_player, 'buy_vehicle', sale_item=sale_item)
            self.DisplayMarketplaceInfo()
            self.update_status_bar()
            self._refresh_assets_now('DisplayRollingStockInfo', current_player)
            QApplication.processEvents()
            self.check_and_eliminate_player(current_player)
            self.add_message(f"Purchased {result['item_name']} for ${fmt_money(result['price'])}.")
            
            from vehicle import Trainset
            trainset = result['item']
            if isinstance(trainset, Trainset):
                quality_text = ""
                if hasattr(trainset, 'locomotive') and trainset.locomotive:
                    loco = trainset.locomotive
                    speed = getattr(loco, 'speed', 'N/A')
                    quality_text = f"Speed: {speed} mph\n"
                item_info = (
                    f"Trainset purchased!\n"
                    f"Locomotive: {result['item_name']}\n"
                    f"Capacity: {result['capacity']}\n"
                    f"{quality_text}"
                    f"Cost: ${fmt_money(result['price'])}\n"
                    f"Remaining Money: ${fmt_money(result['remaining_money'])}\n\n"
                    f"Note: Line quality (affecting ridership) depends on maintenance workers assigned to the line."
                )
                QMessageBox.information(self, "Trainset Purchased", item_info)
        except Exception as e:
            QMessageBox.warning(self, "Purchase Failed", str(e))
        
    
    def buy_vehicle_from_marketplace(self, sale_item):
        self._ensure_correct_player()
        current_player = self.operations.get_current_player(self.current_player_index)
        if not current_player:
            QMessageBox.warning(self, "No Active Players", "No active players remaining.")
            return
        
        current_year = self.operations.get_year()
        # A multiple unit is bought whole: ask how many cars it has (fixed from then on).
        from vehicle import is_multiple_unit
        unit_size = None
        if is_multiple_unit(sale_item.get_item()):
            from qt_auxilliary import ask_multiple_unit_size
            unit_size = ask_multiple_unit_size(self, self.operations, sale_item, current_player, current_year)
            if unit_size is None:
                return
        try:
            result = self.operations.submit_move(current_player, 'buy_vehicle', sale_item=sale_item, unit_size=unit_size)
            self.DisplayMarketplaceInfo()
            self.update_status_bar()
            from vehicle import Locomotive, Ferry, Bus, Railcar
            item = result['item']
            if isinstance(item, Railcar):
                self._refresh_assets_now('DisplayRailcarsInfo', current_player)
            else:
                self._refresh_assets_now('DisplayRollingStockInfo', current_player)
            QApplication.processEvents()
            self.check_and_eliminate_player(current_player)
            self.add_message(f"Purchased {result['item_name']} for ${fmt_money(result['price'])}.")
            
            from vehicle import Trainset as _Trainset
            if isinstance(item, _Trainset):
                from qt_auxilliary import multiple_unit_purchase_message
                item_info = multiple_unit_purchase_message(result)
            elif isinstance(item, Locomotive):
                item_info = (
                    f"Locomotive purchased!\n"
                    f"Name: {result['item_name']}\n"
                    f"Cost: ${fmt_money(result['price'])}\n"
                    f"Remaining Money: ${fmt_money(result['remaining_money'])}\n\n"
                    f"You can assemble this locomotive with railcars to create a trainset."
                )
            elif isinstance(item, Ferry):
                item_info = (
                    f"Ferry purchased!\n"
                    f"Name: {result['item_name']}\n"
                    f"Cost: ${fmt_money(result['price'])}\n"
                    f"Remaining Money: ${fmt_money(result['remaining_money'])}\n\n"
                    f"Capacity: {result['capacity']} passengers"
                )
            elif isinstance(item, Bus):
                item_info = (
                    f"Bus purchased!\n"
                    f"Name: {result['item_name']}\n"
                    f"Cost: ${fmt_money(result['price'])}\n"
                    f"Remaining Money: ${fmt_money(result['remaining_money'])}\n\n"
                    f"Capacity: {result['capacity']} passengers"
                )
            elif isinstance(item, Railcar):
                item_info = (
                    f"Railcar purchased!\n"
                    f"Name: {result['item_name']}\n"
                    f"Capacity: {result['capacity']}\n"
                    f"Cost: ${fmt_money(result['price'])}\n"
                    f"Remaining Money: ${fmt_money(result['remaining_money'])}\n\n"
                    f"You can assemble this railcar with a locomotive to create a trainset."
                )
            else:
                item_info = f"Item purchased!\nCost: ${fmt_money(result['price'])}\nRemaining Money: ${fmt_money(result['remaining_money'])}"
            
            QMessageBox.information(self, "Item Purchased", item_info)
        except Exception as e:
            QMessageBox.warning(self, "Error", str(e))
            if "Out of Stock" in str(e) or "no longer available" in str(e):
                self.DisplayMarketplaceInfo()

    def buy_line_from_marketplace(self, sale_item):
        self._ensure_correct_player()
        current_player = self.operations.get_current_player(self.current_player_index)
        if not current_player:
            QMessageBox.warning(self, "No Active Players", "No active players remaining.")
            return

        current_year = self.operations.get_year()
        try:
            line = sale_item.get_item()
            line_name = getattr(line, 'name', 'Line')
            price = self.operations.get_effective_marketplace_price_for_player(
                current_player, sale_item.get_price(current_year=current_year),
            )
            purchased = self.operations.submit_move(current_player, 'buy_line', sale_item=sale_item)
            if not purchased:
                QMessageBox.warning(self, "Purchase Failed", "Insufficient funds or line unavailable.")
                return
            self.DisplayMarketplaceInfo()
            self.update_status_bar()
            self._refresh_assets_now('DisplayLinesControls', current_player)
            self._schedule_ai_map_refresh()
            QApplication.processEvents()
            self.check_and_eliminate_player(current_player)
            self.add_message(f"Purchased line '{purchased.name}' for ${fmt_money(price)}.")
            QMessageBox.information(
                self,
                "Line Purchased",
                f"Line '{purchased.name}' purchased for ${fmt_money(price)}.\n"
                f"Remaining Money: ${fmt_money(self.operations.get_player_money(current_player))}",
            )
        except Exception as e:
            QMessageBox.warning(self, "Error", str(e))
            self.DisplayMarketplaceInfo()
    
    def on_assemble_trainset_clicked(self):
        
        current_player = self.operations.get_current_player(self.current_player_index)
        if not current_player:
            QMessageBox.warning(self, "No Active Players", "No active players remaining.")
            return
        
        
        locomotives = getattr(current_player, 'locomotives', [])
        railcars = getattr(current_player, 'railcars', [])
        
        if not locomotives:
            QMessageBox.information(self, "Assemble Trainset", "You have no locomotives. Buy one from the marketplace first.")
            return
        
        if not railcars:
            QMessageBox.information(self, "Assemble Trainset", "You have no railcars. Buy some from the marketplace first.")
            return
        
        dlg = QDialog(self)
        dlg.setWindowTitle("Assemble Trainset")
        dlg.setGeometry(200, 200, 500, 400)
        layout = QVBoxLayout()
        
        layout.addWidget(QLabel("Select Locomotive:"))
        loco_combo = QComboBox()
        for i, loco in enumerate(locomotives):
            loco_name = getattr(loco, 'name', f'Locomotive {i}')
            can_have_cars = getattr(loco, 'can_have_railcars', True)
            if not can_have_cars:
                loco_name += " (self-contained, no railcars)"
            loco_combo.addItem(f"{loco_name}", loco)
        layout.addWidget(loco_combo)
        
        def update_railcar_visibility():
            selected_loco = loco_combo.currentData()
            can_have_cars = getattr(selected_loco, 'can_have_railcars', True) if selected_loco else True
            railcar_label.setVisible(can_have_cars)
            railcar_list.setVisible(can_have_cars)
            
            if not can_have_cars:
                info_label.setText(f"Note: {selected_loco.name} is a self-contained unit and cannot have railcars attached.")
            else:
                # Check if locomotive has an associated railcar requirement
                associated_railcar_name = getattr(selected_loco, 'associated_railcar_name', None)
                if associated_railcar_name:
                    info_label.setText(f"Note: {selected_loco.name} can only use '{associated_railcar_name}' railcars.")
                    # Filter railcar list to only show associated railcars
                    railcar_list.clear()
                    for i, car in enumerate(railcars):
                        if car.name == associated_railcar_name:
                            car_name = getattr(car, 'name', f'Railcar {i}')
                            capacity = getattr(car, 'capacity', 0)
                            railcar_list.addItem(f"{car_name} (cap: {capacity})")
                else:
                    info_label.setText("")
                    # Show all railcars
                    railcar_list.clear()
                    for i, car in enumerate(railcars):
                        car_name = getattr(car, 'name', f'Railcar {i}')
                        capacity = getattr(car, 'capacity', 0)
                        railcar_list.addItem(f"{car_name} (cap: {capacity})")
        
        info_label = QLabel("")
        info_label.setStyleSheet("color: blue; font-style: italic;")
        layout.addWidget(info_label)
        
        railcar_label = QLabel("Select Railcars (hold Ctrl to select multiple):")
        layout.addWidget(railcar_label)
        from PyQt6.QtWidgets import QListWidget
        railcar_list = QListWidget()
        railcar_list.setSelectionMode(QListWidget.SelectionMode.MultiSelection)
        for i, car in enumerate(railcars):
            car_name = getattr(car, 'name', f'Railcar {i}')
            capacity = getattr(car, 'capacity', 0)
            railcar_list.addItem(f"{car_name} (cap: {capacity})")
        layout.addWidget(railcar_list)
        
        loco_combo.currentIndexChanged.connect(update_railcar_visibility)
        update_railcar_visibility()
        
        btn_layout = QHBoxLayout()
        assemble_btn = QPushButton("Assemble")
        cancel_btn = QPushButton("Cancel")
        btn_layout.addWidget(assemble_btn)
        btn_layout.addWidget(cancel_btn)
        layout.addLayout(btn_layout)
        
        dlg.setLayout(layout)
        
        def do_assemble():
            selected_loco = loco_combo.currentData()
            if not selected_loco:
                QMessageBox.warning(dlg, "Error", "Please select a locomotive.")
                return
            
            can_have_cars = getattr(selected_loco, 'can_have_railcars', True)
            selected_indices = railcar_list.selectedIndexes()
            
            if can_have_cars:
                if not selected_indices:
                    QMessageBox.warning(dlg, "Error", "Please select at least one railcar.")
                    return
                selected_railcars = [railcars[idx.row()] for idx in selected_indices]
            else:
                if selected_indices:
                    QMessageBox.warning(dlg, "Error", f"{selected_loco.name} is a self-contained unit and cannot have railcars attached.")
                    return
                selected_railcars = []
            
            try:
                result = self.operations.submit_move(current_player, 'assemble_trainset', locomotive=selected_loco, railcars=selected_railcars)
                QMessageBox.information(dlg, "Trainset Assembled", 
                    f"Trainset assembled!\nLocomotive: {result['locomotive_name']}\nRailcars: {result['railcars_count']}\nCapacity: {result['capacity']}")
                dlg.close()
                self._refresh_assets_now('DisplayRollingStockInfo', current_player)
            except Exception as e:
                QMessageBox.warning(dlg, "Error", str(e))
        
        assemble_btn.clicked.connect(do_assemble)
        cancel_btn.clicked.connect(dlg.close)
        dlg.exec()

    def on_edit_line_clicked(self, line, player):
        """Show the line's section in the Lines tab (name, timetable, fare, extend)."""
        if not line or not player:
            QMessageBox.warning(self, "Edit Line", "Invalid line or player.")
            return
        self._show_line_in_lines_tab(self.operations.get_line_name(line))
    
    def _last_year_performance_label(self, *, line=None, station=None) -> QLabel:
        """Read-only label for previous calendar year ridership and fare profit."""
        prev_year = self.operations.get_year() - 1
        start_year = self.operations.get_timeline_start_year()
        label = QLabel()
        if prev_year < start_year:
            label.setText("Last year: no data yet")
            return label
        if line is not None:
            riders = self.operations.get_line_previous_year_ridership(line)
            profit = self.operations.get_line_previous_year_profit(line)
        elif station is not None:
            riders = self.operations.get_station_previous_year_ridership(station)
            profit = self.operations.get_station_previous_year_fare_profit(station)
        else:
            label.setText("Last year: no data yet")
            return label
        label.setText(
            f"Last year ({prev_year}) riders{' at this station' if line is None else ''}: {self.operations.displayed_riders(riders):,} · Fare profit: ${profit:,}"
        )
        label.setToolTip(
            "Ridership and fare revenue from the previous calendar year. "
            "A station's riders are those who boarded there; its fare profit is their share of each line's."
        )
        return label
    
    def on_line_clicked(self, x: float, y: float, lines: list):
        if not lines:
            return
        
        # Check if we're in station creation mode (check Python-side state)
        current_player = self.operations.get_current_player(self.current_player_index)
        if current_player:
            current_player_id = self.operations.get_player_id(current_player)
            current_player_tabs_dict = self.player_tabs_dict.get(current_player_id)
            if current_player_tabs_dict:
                # Check Python-side station creation state
                station_creation_state = getattr(self, '_station_creation_state', {}).get(current_player_id)
                if station_creation_state and station_creation_state.get('active', False):
                    selected_line = station_creation_state.get('line_name')
                    station_name = station_creation_state.get('station_name', '').strip()
                    
                    if selected_line and station_name:
                        # Find matching line - check if any of the clicked lines match
                        matching_line = None
                        for line, check_line_name, owner in lines:
                            if check_line_name == selected_line:
                                matching_line = (line, check_line_name, owner)
                                break
                        
                        if matching_line:
                            line, check_line_name, owner = matching_line
                            grid_x, grid_y = round(float(x), 6), round(float(y), 6)
                            cost = self.operations.calculate_station_cost(
                                1, grid_x, grid_y,
                                player=current_player, station_name=station_name,
                                line_names=[selected_line],
                            )
                            reply = QMessageBox.question(
                                self,
                                "Confirm Add Station",
                                f"Build station '{station_name}' at the clicked location ({grid_x}, {grid_y}) on line '{selected_line}'?\n\n"
                                f"Cost: ${fmt_money(cost)}. The station will be added to the construction tab.",
                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                QMessageBox.StandardButton.No
                            )
                            if reply != QMessageBox.StandardButton.Yes:
                                return
                            try:
                                result = self.operations.submit_move(current_player, 'create_station', station_name=station_name, x=grid_x, y=grid_y, line_names=[selected_line])
                                self.update_status_bar()
                                # Clear station creation state
                                if not hasattr(self, '_station_creation_state'):
                                    self._station_creation_state = {}
                                self._station_creation_state[current_player_id] = {'active': False}
                                
                                # Clear JavaScript state - with safety checks to prevent segfault
                                web_view = current_player_tabs_dict.get(f'map_web_view_{current_player_id}')
                                if not web_view:
                                    web_view = getattr(self, 'map_web_view', None)
                                if web_view:
                                    try:
                                        # Check if web_view is still valid before accessing page
                                        page = self._safe_get_webview_page(web_view)
                                        if page:
                                            page.runJavaScript("window.pendingStationLine = null; window.pendingAddStation = null; window.isCreatingStation = false;")
                                    except (RuntimeError, AttributeError) as e:
                                        # Web view or page has been deleted, ignore
                                        logger.warning("Could not clear JavaScript state: %s", e)
                                
                                # Clear input
                                station_name_input = current_player_tabs_dict.get('station_name_input')
                                if station_name_input:
                                    station_name_input.clear()
                                
                                # Redraw stations/lines in place (no full map reload)
                                self._refresh_after_human_line_build()
                            except Exception as e:
                                QMessageBox.warning(self, "Error", f"Failed to create station job: {str(e)}")
                                # Don't clear state on error - allow user to try again
                            return  # Always return if in station creation mode, even on error
                        else:
                            # Line clicked doesn't match selected line - show warning
                            QMessageBox.warning(self, "Wrong Line", 
                                f"You selected line '{selected_line}' but clicked on a different line. Please click on '{selected_line}' to place the station.")
                            return  # Return to prevent normal line click handling
                    elif not station_name:
                        QMessageBox.warning(self, "Error", "Please enter a station name first.")
                        return  # Return early - don't show line dialog
                    else:
                        # Station creation active but no line selected - shouldn't happen, but return anyway
                        return
        
        if len(lines) == 1:
            line, line_name, owner = lines[0]
            self.show_line_dialog(line, line_name, owner, x, y)
        else:
            dlg = QDialog(self)
            dlg.setWindowTitle("Select Line")
            dlg.setGeometry(200, 200, 400, 300)
            layout = QVBoxLayout()
            layout.addWidget(QLabel(f"Multiple lines at ({x}, {y}). Select one to view:"))
            line_combo = QComboBox()
            for line, line_name, owner in lines:
                owner_name = owner.get_name() if owner else "None"
                line_combo.addItem(f"{line_name} (Owner: {owner_name})", (line, line_name, owner))
            layout.addWidget(line_combo)
            btn_layout = QHBoxLayout()
            ok_btn = QPushButton("View")
            cancel_btn = QPushButton("Cancel")
            btn_layout.addWidget(ok_btn)
            btn_layout.addWidget(cancel_btn)
            layout.addLayout(btn_layout)
            dlg.setLayout(layout)
            
            def do_view():
                line, line_name, owner = line_combo.currentData()
                dlg.close()
                self.show_line_dialog(line, line_name, owner, x, y)
            
            ok_btn.clicked.connect(do_view)
            cancel_btn.clicked.connect(dlg.close)
            dlg.exec()
    
    def show_line_dialog(self, line, line_name: str, owner, x: float, y: float):
        """Your own line: its section in the Lines tab (where it is edited). Another company's
        line: a view-only Line Information window."""
        current_player = self.operations.get_current_player(self.current_player_index)
        is_owner = current_player and owner and self.operations.get_player_id(owner) == self.operations.get_player_id(current_player)
        if is_owner:
            self._show_line_in_lines_tab(line_name)
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Line Information")
        dlg.setGeometry(200, 200, 500, 400)
        layout = QVBoxLayout()
        layout.addWidget(self._line_details_panel(line, line_name, owner, editable=False))
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(dlg.close)
        layout.addWidget(close_btn)
        dlg.setLayout(layout)
        dlg.exec()

    def _rebuild_lines_toc(self, player_id) -> None:
        """The Lines tab's contents bar: a button per line that scrolls to its section."""
        d = self.player_tabs_dict.get(player_id) or {}
        toc = d.get('lines_toc_layout')
        if toc is None:
            return
        try:
            self._clear_layout_widgets(toc)
            while toc.count():
                toc.takeAt(0)
        except RuntimeError:
            return
        header = QLabel("Lines")
        header.setStyleSheet("font-weight: bold;")
        toc.addWidget(header)
        sections = d.get('line_sections') or {}
        live = {}
        for name, box in sections.items():
            try:
                box.isVisible()
                live[name] = box
            except RuntimeError:
                continue
        d['line_sections'] = live
        for name in sorted(live):
            btn = QPushButton(name)
            btn.setFlat(True)
            btn.setStyleSheet("text-align: left; padding: 2px 4px;")
            btn.setToolTip(f"Scroll to {name}")
            btn.clicked.connect(lambda _=False, n=name, pid=player_id: self._scroll_to_line_section(pid, n))
            toc.addWidget(btn)
        if not live:
            toc.addWidget(QLabel("No lines yet."))

    def _scroll_to_line_section(self, player_id, line_name: str) -> None:
        d = self.player_tabs_dict.get(player_id) or {}
        box = (d.get('line_sections') or {}).get(line_name)
        scroll = d.get('lines_scroll')
        if box is None or scroll is None:
            return
        try:
            _scroll_to(scroll, box)
        except RuntimeError:
            pass

    def _show_line_in_lines_tab(self, line_name: str) -> None:
        """Open the Lines tab and scroll to the line's section."""
        self._open_current_player_tab()
        self._open_active_player_subtab("Lines")
        d = self.player_tabs_dict.get(self.current_player_index, {})
        if (d.get('line_sections') or {}).get(line_name) is None:
            # (a line built a moment ago: the list has not been made again since)
            self._refresh_assets_now('DisplayLinesControls',
                                     self.operations.get_current_player(self.current_player_index))
            if (d.get('line_sections') or {}).get(line_name) is None:
                return
        QTimer.singleShot(0, lambda: self._scroll_to_line_section(self.current_player_index, line_name))

    def _line_details_panel(self, line, line_name: str, owner, editable: bool) -> QWidget:
        """A line's figures, timetable and (for its owner) fare, name and Extend on Map: shown in
        the line's section of the Lines tab, or in the Line Information window for others."""
        is_owner = bool(editable)
        current_player = self.operations.get_current_player(self.current_player_index)
        stats = self.operations.get_line_stats(line)
        panel = QWidget()
        layout = QVBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        panel.setLayout(layout)

        layout.setSpacing(2)
        if not is_owner:
            layout.addWidget(QLabel(f"Line: {stats['name']}"))
            layout.addWidget(QLabel(f"Owner: {stats['owner_name']}"))
        if not is_owner:   # (statistics only in the view-only window; the Lines tab keeps to controls)
            layout.addWidget(QLabel(f"Route length: {stats['route_length']} segments · Stations: {stats['num_stations']}"
                                    f" · Vehicles: {stats['num_vehicles']}"))
        from inflation_utils import format_fare_display
        if not is_owner:
            layout.addWidget(QLabel(f"Fare: {format_fare_display(stats['fare'])}"))
        if not is_owner:
            layout.addWidget(self._last_year_performance_label(line=line))
            layout.addWidget(QLabel(f"Profit (this year): ${stats['profit']:,} · Maintenance: ${stats['maintenance']:,}"))
        if hasattr(line, 'schedule') and not hasattr(line, 'set_schedule_frequency'):
            layout.addWidget(QLabel(f"Schedule: {self.operations.get_line_schedule_display(line)}"))
        # Schedule (for lines with one): editable by the owner, view-only for everyone else.
        schedule_box = None
        if hasattr(line, 'schedule') and hasattr(line, 'set_schedule_frequency'):
            from game_presets import SCHEDULE_FREQUENCY_STEP, format_schedule_frequency
            schedule_group = QGroupBox(
                "Schedule (trains/hour)" if is_owner else "Schedule (trains/hour) — view only"
            )
            schedule_layout = QVBoxLayout()
            schedule_controls = QHBoxLayout()
            def schedule_spin_max(period: str) -> float:
                if hasattr(line, 'get_max_frequency_per_hour'):
                    return max(0.0, float(line.get_max_frequency_per_hour(period)))
                return 60.0

            def _make_schedule_spin(period: str, default: float) -> QDoubleSpinBox:
                spin = QDoubleSpinBox()
                spin.setMinimum(0.0)
                spin.setMaximum(schedule_spin_max(period))
                spin.setSingleStep(SCHEDULE_FREQUENCY_STEP)
                spin.setDecimals(2)
                stored = float(getattr(line, 'schedule', {}).get(period, default) or 0)
                spin.setValue(min(stored, spin.maximum()))
                spin.setToolTip(
                    "Trains per hour in this period. Below 1/hr shows as an interval "
                    "(e.g. 0.5 = one train every 2 hours)."
                )
                if not is_owner:
                    from PyQt6.QtWidgets import QAbstractSpinBox
                    spin.setReadOnly(True)
                    spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
                    spin.setToolTip("Another company's timetable (trains per hour); only its owner can change it.")
                return spin

            peak_label = QLabel("Peak:")
            peak_spin = _make_schedule_spin('peak', 4.0)
            schedule_controls.addWidget(peak_label)
            schedule_controls.addWidget(peak_spin)
            off_peak_label = QLabel("Off Peak:")
            off_peak_spin = _make_schedule_spin('off_peak', 2.0)
            schedule_controls.addWidget(off_peak_label)
            schedule_controls.addWidget(off_peak_spin)
            night_label = QLabel("Night:")
            night_spin = _make_schedule_spin('night', 1.0)
            schedule_controls.addWidget(night_label)
            schedule_controls.addWidget(night_spin)
            max_freq_label = QLabel(
                f"Max: {format_schedule_frequency(line.get_max_frequency_per_hour('peak'))}"
                if hasattr(line, 'get_max_frequency_per_hour') else ""
            )
            schedule_controls.addWidget(max_freq_label)
            schedule_layout.addLayout(schedule_controls)

            schedule_summary_label = QLabel("")
            schedule_layout.addWidget(schedule_summary_label)
            workshop_trains = self.operations.line_trains_in_workshop(line)
            if workshop_trains:
                limited = QLabel(
                    f"<b>Schedule {self.operations.SCHEDULE_MAINTENANCE_NOTE}</b> this year: "
                    f"{len(workshop_trains)} train(s) in the workshop and no spare trainset to take their place.")
                limited.setStyleSheet("color: #c60;")
                limited.setWordWrap(True)
                schedule_layout.addWidget(limited)

            def refresh_schedule_summary():
                schedule_summary_label.setText(
                    "Peak: "
                    f"{format_schedule_frequency(peak_spin.value())} · "
                    "Off peak: "
                    f"{format_schedule_frequency(off_peak_spin.value())} · "
                    "Night: "
                    f"{format_schedule_frequency(night_spin.value())}"
                )

            current_year = self.operations.get_year()
            schedule_cost_label = QLabel("")
            schedule_cost_label.setToolTip(
                "Train operating cost (fuel per train-hour) at this timetable, line capacity, and previous-year ridership."
            )
            schedule_layout.addWidget(schedule_cost_label)

            def refresh_schedule_cost_label():
                year = self.operations.get_year()
                schedule = {
                    'peak': peak_spin.value(),
                    'off_peak': off_peak_spin.value(),
                    'night': night_spin.value(),
                }
                annual = self.operations.get_line_operating_cost(line, schedule=schedule, year=year)
                train_hours = self.operations.get_line_train_hours(line, schedule=schedule)
                per_hour = self.operations.get_schedule_operating_cost_per_train_hour(year, line)
                capacity = self.operations.get_line_annual_capacity(line, schedule=schedule)
                prev_riders = self.operations.get_line_previous_year_ridership(line)
                total_riders = self.operations.get_line_ridership_for_year(line, year)
                schedule_cost_label.setText(
                    f"Operating cost (fuel, crew, upkeep): ${annual:,} a year ({train_hours:,.0f} train-hours at ${per_hour:,.2f}, {year})\n"
                    f"Capacity: {capacity:,} passengers/year\n"
                    f"Previous year riders: {self.operations.displayed_riders(prev_riders):,}\n"
                    f"Total riders/year: {self.operations.displayed_riders(total_riders):,}"
                )

            refresh_schedule_cost_label()
            refresh_schedule_summary()

            def update_schedule():
                self.operations.submit_move(self._acting_player(), 'set_schedule', line=line, schedule={
                    'peak': peak_spin.value(),
                    'off_peak': off_peak_spin.value(),
                    'night': night_spin.value(),
                })
                for spin, period in (
                    (peak_spin, 'peak'), (off_peak_spin, 'off_peak'), (night_spin, 'night')
                ):
                    spin.setMaximum(schedule_spin_max(period))
                    actual = float(line.schedule.get(period, 0) or 0)
                    if abs(spin.value() - actual) > 1e-9:
                        spin.blockSignals(True)
                        spin.setValue(actual)
                        spin.blockSignals(False)
                if hasattr(line, 'get_max_frequency_per_hour'):
                    max_freq_label.setText(
                        f"Max: {format_schedule_frequency(line.get_max_frequency_per_hour('peak'))}"
                    )
                refresh_schedule_cost_label()
                refresh_schedule_summary()
            if is_owner:
                peak_spin.valueChanged.connect(update_schedule)
                off_peak_spin.valueChanged.connect(update_schedule)
                night_spin.valueChanged.connect(update_schedule)
            if is_owner:
                schedule_summary_label.hide()
                schedule_cost_label.hide()
                schedule_controls.insertWidget(0, QLabel("Trains/hour —"))
                schedule_controls.addStretch()
            schedule_layout.setContentsMargins(0, 0, 0, 0)
            schedule_group.setLayout(schedule_layout)
            if is_owner:
                schedule_group.setTitle("")
                schedule_group.setFlat(True)
                schedule_group.setStyleSheet("QGroupBox { border: none; margin-top: 0; padding-top: 0; }")
            schedule_box = schedule_group
            if not is_owner:
                layout.addWidget(schedule_group)

        if is_owner:
            if schedule_box is not None:
                layout.addWidget(schedule_box)

            name_layout = QHBoxLayout()
            name_layout.addWidget(QLabel("Line name:"))
            name_edit = QLineEdit(stats['name'])
            name_layout.addWidget(name_edit)
            rename_btn = QPushButton("Rename")
            name_layout.addWidget(rename_btn)
            # Extensions are drawn on the map.
            extend_btn = QPushButton("Extend on Map…")
            extend_btn.setToolTip("Click the new points on the map.")

            def do_extend():
                tabs = self.player_tabs_dict.get(self.operations.get_player_id(current_player)) or {}
                self._start_line_extension_from_popup(tabs, line_name)

            extend_btn.clicked.connect(do_extend)
            name_layout.addWidget(extend_btn)
            duplicate_btn = QPushButton("Duplicate…")
            duplicate_btn.setToolTip("A second line on the same track, free: choose its name and stations.")
            duplicate_btn.clicked.connect(lambda: self._show_duplicate_line_dialog(line_name))
            name_layout.addWidget(duplicate_btn)
            layout.addLayout(name_layout)

            def do_rename():
                new_name = name_edit.text().strip()
                if not new_name:
                    QMessageBox.warning(self, "Rename Line", "Line name cannot be empty.")
                    return
                if new_name == line_name:
                    return
                try:
                    self.operations.submit_move(self._acting_player(), 'rename_line', line=line, new_name=new_name)
                    self.add_message(f"Line '{line_name}' renamed to '{new_name}'.")
                    self._refresh_after_human_line_build()
                except Exception as e:
                    QMessageBox.warning(self, "Rename Line", f"Failed to rename the line: {str(e)}")

            rename_btn.clicked.connect(do_rename)
            name_edit.returnPressed.connect(do_rename)
        return panel
    
    def _duplicate_from_map(self, player_id, line_name) -> None:
        """Duplicate Line was clicked in a line's pop-up on the map."""
        if not line_name or line_name in ("null", "undefined"):
            return
        player = self._acting_player()
        if player is None or line_name not in (player.get_line_names() or []):
            QMessageBox.warning(self, "Duplicate Line", "You can only duplicate your own lines, once they are built.")
            return
        self._show_duplicate_line_dialog(str(line_name))

    def _show_map_tab(self, player_id) -> None:
        tabs = self.player_tabs_dict.get(player_id) or {}
        player_tabs, map_tab = tabs.get('player_tabs'), tabs.get('map_tab')
        if player_tabs is not None and map_tab is not None and player_tabs.indexOf(map_tab) >= 0:
            player_tabs.setCurrentWidget(map_tab)

    def _start_duplicate_segment(self, player_id, line_name: str) -> None:
        """Let the player click the two ends of the stretch to duplicate on the map."""
        import json
        tabs = self.player_tabs_dict.get(player_id) or {}
        if (self.operations.get_map_lines() or {}).get(line_name) is None:
            QMessageBox.warning(self, "Duplicate Segment", f"Line '{line_name}' is not built yet.")
            return
        page = self._safe_get_webview_page(tabs.get(f'map_web_view_{player_id}') or self.map_web_view)
        if not page:
            QMessageBox.warning(self, "Duplicate Segment", "Open the Map tab first.")
            return
        if self._any_map_edit_in_progress() and not tabs.get('duplicate_segment_active'):
            QMessageBox.warning(self, "Duplicate Segment", "Finish or cancel what you are drawing or selling on the map first.")
            return
        page.runJavaScript(f"window.startLineSegmentSell({json.dumps(line_name)});")
        tabs['duplicate_segment_active'] = True
        for key, on in (('duplicate_segment_btn', False), ('cancel_duplicate_btn', True)):
            if tabs.get(key) is not None:
                tabs[key].setEnabled(on)
        if tabs.get('duplicate_points_label') is not None:
            tabs['duplicate_points_label'].setText(f"Click 2 points on {line_name}.")

    def _end_duplicate_segment(self, player_id) -> None:
        tabs = self.player_tabs_dict.get(player_id) or {}
        tabs['duplicate_segment_active'] = False
        page = self._safe_get_webview_page(tabs.get(f'map_web_view_{player_id}') or self.map_web_view)
        if page:
            page.runJavaScript("window.cancelLineSegmentSell();")
        for key, on in (('duplicate_segment_btn', True), ('cancel_duplicate_btn', False)):
            if tabs.get(key) is not None:
                tabs[key].setEnabled(on)
        if tabs.get('duplicate_points_label') is not None:
            tabs['duplicate_points_label'].setText("Clicks: 0/2")

    def _show_duplicate_clicks(self, player_id, count) -> None:
        tabs = self.player_tabs_dict.get(player_id) or {}
        label = tabs.get('duplicate_points_label')
        if label is not None and tabs.get('duplicate_segment_active') and count:
            label.setText(f"Clicks: {int(count)}/2")

    def _duplicate_segment_clicked(self, player_id, result) -> None:
        """Both ends were clicked: ask for the new line's name and stations."""
        import json
        tabs = self.player_tabs_dict.get(player_id) or {}
        if not tabs.get('duplicate_segment_active') or not result or result in ("null", "undefined"):
            return
        self._end_duplicate_segment(player_id)
        try:
            data = json.loads(result)
            ends = self.operations.convert_latlon_points_to_grid(data['points'][:2])
            line_name = data['lineName']
        except Exception as e:
            QMessageBox.warning(self, "Duplicate Segment", str(e))
            return
        # (not inside the web page's callback: the dialog waits for the player)
        QTimer.singleShot(0, lambda: self._show_duplicate_line_dialog(line_name, stretch=tuple(ends)))

    def _show_duplicate_line_dialog(self, line_name: str, stretch: tuple = None) -> None:
        """Ask for a name and the stations to serve, then duplicate the line (free, the same track
        and fare, an empty timetable), or only the ``stretch`` of it between two places."""
        ops = self.operations
        line = (ops.get_map_lines() or {}).get(line_name)
        if line is None:
            QMessageBox.warning(self, "Duplicate Line", f"Line '{line_name}' is not built yet.")
            return

        try:
            stations = ops.stretch_of_line(line, *stretch)[2] if stretch else ops.line_stations_in_order(line)
        except ValueError as e:
            QMessageBox.warning(self, "Duplicate Line", str(e))
            return
        least = 0 if stretch else 2
        dlg = QDialog(self)
        dlg.setWindowTitle(f"Duplicate {'a segment of ' if stretch else ''}{line_name}")
        dlg.resize(380, 460)
        layout = QVBoxLayout(dlg)
        about = QLabel("Free. The new line runs on the same track" +
                       (" between the two places you clicked," if stretch else "") + " with the same fare. "
                       "Its timetable starts empty and it has no vehicles yet.")
        about.setWordWrap(True)
        layout.addWidget(about)
        layout.addWidget(QLabel("Name of the new line:"))
        name_edit = QLineEdit()
        name_edit.setPlaceholderText(f"e.g. {line_name} Express")
        layout.addWidget(name_edit)
        count_label = QLabel()
        layout.addWidget(count_label)
        station_list = QListWidget()
        for station in stations:
            item = QListWidgetItem(ops.get_station_name(station))
            item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
            station_list.addItem(item)
        layout.addWidget(station_list, 1)

        def chosen() -> list:
            return [st for i, st in enumerate(stations)
                    if station_list.item(i).checkState() == Qt.CheckState.Checked]

        def set_all(state):
            for i in range(station_list.count()):
                station_list.item(i).setCheckState(state)

        pick_row = QHBoxLayout()
        for text, state in (("All stations", Qt.CheckState.Checked), ("None", Qt.CheckState.Unchecked)):
            btn = QPushButton(text)
            btn.setAutoDefault(False)
            btn.clicked.connect(lambda _checked=False, state=state: set_all(state))
            pick_row.addWidget(btn)
        pick_row.addStretch()
        if not stretch:
            segment_btn = QPushButton("Only a Segment…")
            segment_btn.setToolTip("Click where the new line starts and ends on the map.")
            segment_btn.setAutoDefault(False)

            def pick_segment():
                dlg.reject()
                player_id = ops.get_player_id(self._acting_player())
                self._show_map_tab(player_id)
                self._start_duplicate_segment(player_id, line_name)

            segment_btn.clicked.connect(pick_segment)
            pick_row.addWidget(segment_btn)
        layout.addLayout(pick_row)
        buttons = QHBoxLayout()
        create_btn, cancel_btn = QPushButton("Create Line"), QPushButton("Cancel")
        create_btn.setDefault(True)
        cancel_btn.setAutoDefault(False)
        buttons.addStretch()
        buttons.addWidget(create_btn)
        buttons.addWidget(cancel_btn)
        layout.addLayout(buttons)

        def refresh():
            n = len(chosen())
            count_label.setText(f"Stations it serves: {n} of {len(stations)}"
                                + ("" if n >= 2 else " (at least two are needed)" if least
                                   else " (it needs two to carry riders: you can add stations later)"))
            create_btn.setEnabled(n >= least and bool(name_edit.text().strip()))

        def create():
            new_name = name_edit.text().strip()
            try:
                ops.submit_move(self._acting_player(), 'duplicate_line', line_name=line_name,
                                new_name=new_name, stations=chosen(), stretch=stretch)
            except Exception as e:
                QMessageBox.warning(dlg, "Duplicate Line", str(e))
                return
            dlg.accept()
            self.add_message(f"Line '{new_name}' now shares the track of '{line_name}'. "
                             "Give it vehicles and a timetable to run it.")
            self._refresh_after_human_line_build()

        name_edit.textChanged.connect(refresh)
        station_list.itemChanged.connect(refresh)
        create_btn.clicked.connect(create)
        cancel_btn.clicked.connect(dlg.reject)
        refresh()
        name_edit.setFocus()
        dlg.exec()

    def _prompt_rename_station(self, station_name: str, x: float, y: float) -> None:
        """Ask for a new name for the station at grid (x, y), and nothing else."""
        import math
        near = [st for st, _line_name, _line in self.operations.get_stations_at_point(x, y)]
        if not near:
            game_map = self.operations.get_map()
            near = [st for st in (getattr(game_map, 'stations', None) or []) if st.name == station_name]
        if not near:
            QMessageBox.warning(self, "Station Not Found", f"Could not find station '{station_name}'.")
            return
        # The station clicked: the closest one, by name where two are equally close.
        station = min(near, key=lambda st: (round(math.hypot(st.get_x() - x, st.get_y() - y), 2),
                                            st.name != station_name))
        old_name = station.name
        new_name, ok = QInputDialog.getText(self, "Rename Station", "New station name:", text=old_name)
        new_name = new_name.strip()
        if not ok or new_name == old_name:
            return
        # A merged hub (several stops at one spot) is one station: all of its stops get the name.
        hub = [station]
        for st in near:
            if (all(st is not other for other in hub)
                    and round(st.get_x(), 2) == round(station.get_x(), 2)
                    and round(st.get_y(), 2) == round(station.get_y(), 2)):
                hub.append(st)
        try:
            for st in hub:
                if st.name != new_name:
                    self.operations.submit_move(self._acting_player(), 'rename_station', station=st, new_name=new_name)
            self.add_message(f"Station '{old_name}' renamed to '{new_name}'.")
        except Exception as e:
            QMessageBox.warning(self, "Rename Station", f"Failed to rename the station: {e}")
        self._refresh_after_human_line_build()

    def on_unassign_trainset_clicked(self):
        current_player = self.operations.get_current_player(self.current_player_index)
        if not current_player:
            QMessageBox.warning(self, "No Active Players", "No active players remaining.")
            return
        
        assigned = []
        for ts in self.operations.get_player_trainsets(current_player):
            if self.operations.get_trainset_line_assignment(ts) is not None:
                assigned.append(ts)
        
        if not assigned:
            QMessageBox.information(self, "No Assigned Trainsets", "You don't have any trainsets assigned to lines.")
            return
        
        dlg = QDialog(self)
        dlg.setWindowTitle("Unassign Trainset from Line")
        dlg.setGeometry(200, 200, 400, 200)
        l = QVBoxLayout()
        
        l.addWidget(QLabel("Select Trainset to Unassign:"))
        ts_combo = QComboBox()
        for i, ts in enumerate(assigned):
            loco_name = self.operations.get_trainset_locomotive_name(ts)
            line_name = self.operations.get_trainset_line_assignment(ts)
            opt = f"Trainset {i+1}: {loco_name} (on {line_name})"
            ts_combo.addItem(opt, ts)
        l.addWidget(ts_combo)
        
        btn_layout = QHBoxLayout()
        ok = QPushButton("Unassign")
        cancel = QPushButton("Cancel")
        btn_layout.addWidget(ok)
        btn_layout.addWidget(cancel)
        l.addLayout(btn_layout)
        dlg.setLayout(l)
        
        def do_unassign():
            selected_ts = ts_combo.currentData()
            try:
                
                result = self.operations.submit_move(current_player, 'unassign_trainset', trainset=selected_ts)
                self.add_message(f"Trainset unassigned from {result['line_name']}.")
                dlg.close()
                self._refresh_assets_now('DisplayRollingStockInfo', current_player)
                QMessageBox.information(self, "Unassigned", f"Trainset unassigned from {result['line_name']}")
            except Exception as e:
                QMessageBox.warning(self, "Error", str(e))
        
        ok.clicked.connect(do_unassign)
        cancel.clicked.connect(dlg.close)
        dlg.exec()

    def _assign_to_line_button(self, vehicle, player, move: str, now_on: str = None) -> QPushButton:
        """'Assign to Line' drop-down menu of a spare vehicle: the company's lines of its kind;
        choosing one puts the vehicle on it at once. ``move`` is 'assign_trainset' or
        'assign_vehicle' (buses, ferries and boats). 'Change Line' for one that is ``now_on`` a line:
        it takes its engineer along."""
        def fill(menu):
            def note(text):
                menu.addAction(text).setEnabled(False)
            ops = self.operations
            names, kind = self._lines_for_vehicle(vehicle, player, move)
            if not names:
                note(f"You have no {kind} line")
                return
            if now_on:
                note(f"Now on {now_on}".replace('&', '&&'))
                names, can_run = [n for n in names if n != now_on], True
                if not names:
                    note(f"You have no other {kind} line")
                    return
            else:
                free = ops.get_player_engineer_count(player) - ops.get_player_assigned_trainsets_count(player)
                can_run = free > 0
                note(f"Free engineers: {free}" if can_run else "No free engineer: hire one first")
            menu.addSeparator()
            lines = ops.get_map_lines() or {}
            loco = getattr(vehicle, 'locomotive', None)
            for name in names:
                missing = self._line_lacks_power_for(loco, lines.get(name))
                text = name + (f" ({missing})" if missing else "")
                action = menu.addAction(text.replace('&', '&&'))
                action.setEnabled(can_run and not missing)
                action.triggered.connect(lambda _=False, n=name: self._assign_to_line(vehicle, player, move, n))
        if now_on:
            return self._menu_button("Change Line", "Choose another line for it to run on.", fill)
        return self._menu_button("Assign to Line", "Choose the line it will run on.", fill)

    def _lines_for_vehicle(self, vehicle, player, move: str) -> tuple:
        """(names of the company's lines the vehicle can run on, what kind they are)."""
        if move == 'assign_trainset':
            return sorted(self.operations.get_player_rail_line_names(player) or []), "rail"
        from line import Bus as BusLine, Ferry as FerryLine
        from vehicle import Bus as BusVehicle
        line_type, kind = (BusLine, "bus") if isinstance(vehicle, BusVehicle) else (FerryLine, "ferry")
        lines = self.operations.get_map_lines() or {}
        return sorted(n for n in (self.operations.get_player_line_names(player) or [])
                      if isinstance(lines.get(n), line_type)), kind

    def _assign_to_line(self, vehicle, player, move: str, line_name: str) -> None:
        key = 'trainset' if move == 'assign_trainset' else 'vehicle'
        try:
            self.operations.submit_move(player, move, line_name=line_name, **{key: vehicle})
        except Exception as e:
            QMessageBox.warning(self, "Assignment Failed", str(e))
            return
        self.add_message(f"{'Trainset' if key == 'trainset' else 'Vehicle'} assigned to {line_name}.")
        # (once the menu, which is part of the list, has closed)
        QTimer.singleShot(0, lambda: self._refresh_assets_now('DisplayRollingStockInfo', player))

    @staticmethod
    def _menu_button(text: str, tip: str, fill) -> QPushButton:
        """A button that opens a drop-down menu, made by ``fill(menu)`` each time it is opened
        (what it offers changes)."""
        button = QPushButton(text)
        button.setToolTip(tip)
        menu = QMenu(button)
        button.setMenu(menu)

        def refill():
            menu.clear()
            fill(menu)
        menu.aboutToShow.connect(refill)
        return button

    def _trainset_menu_buttons(self, trainset, player) -> list:
        """The Locomotive menu (swap in a spare one) and Railcars menu (add a spare car, take one
        off, take the train apart) of a trainset. None for a multiple unit: it cannot change."""
        if getattr(trainset, 'self_contained', False):
            return []
        ops = self.operations

        def note(menu, text):
            menu.addAction(text).setEnabled(False)

        def info_of(menu):
            try:
                return ops.get_modify_trainset_info(player, trainset)
            except ValueError as e:
                note(menu, str(e))
                return None

        def by_kind(vehicles, text):
            """[(text with the count, one of them)], alike vehicles together."""
            kinds = {}
            for v in vehicles:
                kinds.setdefault(text(v), []).append(v)
            return [(name + (f" × {len(vs)}" if len(vs) > 1 else ""), vs[0]) for name, vs in sorted(kinds.items())]

        def add(menu, text, action):
            item = menu.addAction(text.replace('&', '&&'))
            # (once the menu, which is part of the list, has closed)
            item.triggered.connect(lambda _=False: QTimer.singleShot(0, action))
            return item

        def move(done, name, **args):
            try:
                result = ops.submit_move(player, name, trainset=trainset, **args)
            except Exception as e:
                QMessageBox.warning(self, "Change Trainset", str(e))
                return
            self.add_message(done(result))
            self._refresh_assets_now('DisplayRollingStockInfo', player)

        def fill_locomotives(menu):
            info = info_of(menu)
            if info is None:
                return
            spare = info.get('compatible_locomotives') or []
            if not spare:
                note(menu, "No spare locomotive fits this train")
                return
            note(menu, "Swap for a spare:")
            line = (ops.get_map_lines() or {}).get(ops.get_trainset_line_assignment(trainset))
            for text, loco in by_kind(spare, lambda l: str(getattr(l, 'name', 'Locomotive'))):
                missing = self._line_lacks_power_for(loco, line) if line is not None else ""
                item = add(menu, text + (f" (its line has {missing})" if missing else ""), lambda l=loco: move(
                    lambda r: f"Locomotive replaced: {r['old_locomotive_name']} → {r['new_locomotive_name']}.",
                    'replace_locomotive', new_locomotive=l))
                item.setEnabled(not missing)

        def fill_railcars(menu):
            info = info_of(menu)
            if info is None:
                return
            cars, most = info.get('cars') or [], info.get('max_cars')

            def car_text(c):
                return f"{ops.get_vehicle_name(c)} ({ops.get_vehicle_capacity(c)} seats)"

            def changed(what):
                return lambda r: f"{what}: {r['cars_count']}/{most} cars, capacity {r['capacity']}."
            note(menu, f"{len(cars)} of {most} cars")
            menu.addSeparator()
            if info.get('can_add_cars'):
                spare = info.get('compatible_railcars') or []
                if not spare:
                    note(menu, "No spare railcar fits this train")
                for text, car in by_kind(spare, car_text):
                    add(menu, f"Add {text}", lambda c=car: move(changed("Railcar added"), 'add_railcar', railcar=c))
            else:
                note(menu, "The train is full")
            if cars:
                menu.addSeparator()
                for text, car in by_kind(cars, car_text):
                    add(menu, f"Remove {text}",
                        lambda c=car: move(changed("Railcar removed"), 'remove_railcar', railcar=c))
            menu.addSeparator()
            add(menu, "Take Train Apart", lambda: self._take_trainset_apart(trainset, player))

        buttons = [self._menu_button("Locomotive", "Swap its locomotive for a spare one.", fill_locomotives)]
        if getattr(ops.get_trainset_locomotive(trainset), 'can_have_railcars', True):
            buttons.append(self._menu_button("Railcars", "Add or remove railcars, or take the train apart.", fill_railcars))
        return buttons

    @staticmethod
    def _line_lacks_power_for(locomotive, line) -> str:
        """What the line lacks that the locomotive needs ('no overhead wire'...), '' if nothing."""
        return ", ".join(text for need, has, text in (
            ('needs_overhead_wire', 'has_overhead_wire', "no overhead wire"),
            ('needs_third_rail', 'has_third_rail', "no third rail"),
        ) if getattr(locomotive, need, False) and not getattr(line, has, False))

    def _take_trainset_apart(self, trainset, player) -> None:
        """Its locomotive and railcars become spares."""
        line_name = self.operations.get_trainset_line_assignment(trainset)
        if line_name:
            reply = QMessageBox.question(
                self, "Trainset Assigned",
                f"This trainset is assigned to line '{line_name}'. Taking it apart will unassign it. Continue?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return
        cars = len(self.operations.get_trainset_cars(trainset))
        try:
            if line_name:
                self.operations.submit_move(player, 'unassign_trainset', trainset=trainset)
            self.operations.submit_move(player, 'disassemble_trainset', trainset=trainset)
        except Exception as e:
            QMessageBox.warning(self, "Take Train Apart", str(e))
        else:
            self.add_message(f"Trainset taken apart: its locomotive and {cars} railcar(s) are spares now.")
        self._refresh_assets_now('DisplayRollingStockInfo', player)

    def on_unassign_trainset_for_trainset(self, trainset, player):
        """Unassign this trainset from its line."""
        current_player = self.operations.get_current_player(self.current_player_index)
        if not current_player or self.operations.get_player_id(current_player) != self.operations.get_player_id(player):
            return
        try:
            result = self.operations.submit_move(player, 'unassign_trainset', trainset=trainset)
            self.add_message(f"Trainset unassigned from {result['line_name']}.")
            QMessageBox.information(self, "Unassigned", f"Trainset unassigned from {result['line_name']}")
            self._refresh_assets_now('DisplayRollingStockInfo', player)
        except Exception as e:
            QMessageBox.warning(self, "Error", str(e))
    
    def on_sell_trainset_clicked(self):
        
        current_player = self.operations.get_current_player(self.current_player_index)
        if not current_player:
            QMessageBox.warning(self, "No Active Players", "No active players remaining.")
            return
        
        
        trainsets = self.operations.get_player_trainsets(current_player)
        if not trainsets:
            QMessageBox.information(self, "No Trainsets", "You don't have any trainsets to sell.")
            return
        
        dlg = QDialog(self)
        dlg.setWindowTitle("Sell Trainset for Half Price")
        dlg.setGeometry(200, 200, 500, 300)
        layout = QVBoxLayout()
        
        layout.addWidget(QLabel("Select trainset to sell (you will receive half its original purchase price):"))
        trainset_combo = QComboBox()
        trainset_info = []
        for i, trainset in enumerate(trainsets):
            loco_name = self.operations.get_trainset_locomotive_name(trainset)
            num_cars = len(self.operations.get_trainset_cars(trainset))
            capacity = self.operations.get_trainset_capacity(trainset)
            current_year = self.operations.get_year()
            original_price = trainset.get_price(current_year)
            sale_price = original_price // 2
            desc = f"Trainset {i+1}: {loco_name} ({num_cars} cars, cap={capacity}) - Sell for ${fmt_money(sale_price)} (half of ${fmt_money(original_price)})"
            trainset_combo.addItem(desc, trainset)
            trainset_info.append({'trainset': trainset, 'sale_price': sale_price, 'original_price': original_price})
        layout.addWidget(trainset_combo)
        
        
        def update_price_display(index):
            if 0 <= index < len(trainset_info):
                info = trainset_info[index]
                price_label.setText(f"Sale Price: ${fmt_money(info['sale_price'])} (half of ${fmt_money(info['original_price'])})")
        
        price_label = QLabel()
        if trainset_info:
            update_price_display(0)
        trainset_combo.currentIndexChanged.connect(update_price_display)
        layout.addWidget(price_label)
        
        btn_layout = QHBoxLayout()
        sell_btn = QPushButton("Sell for Half Price")
        cancel_btn = QPushButton("Cancel")
        btn_layout.addWidget(sell_btn)
        btn_layout.addWidget(cancel_btn)
        layout.addLayout(btn_layout)
        
        dlg.setLayout(layout)
        
        def do_sell():
            selected_index = trainset_combo.currentIndex()
            if selected_index < 0 or selected_index >= len(trainsets):
                return
            
            selected_trainset = trainsets[selected_index]
            
            try:
                
                result = self.operations.submit_move(current_player, 'sell_trainset', trainset=selected_trainset)
                self.add_message(f"Trainset sold for ${fmt_money(result['sale_price'])}.")
                QMessageBox.information(dlg, "Trainset Sold", 
                    f"Trainset sold for ${fmt_money(result['sale_price'])} (half of ${fmt_money(result['original_price'])}).\n"
                    f"New balance: ${fmt_money(result['new_money'])}")
                dlg.close()
                
                self.DisplayMarketplaceInfo()
                self._refresh_assets_now('DisplayRollingStockInfo', current_player)
                self.update_status_bar()
            except Exception as e:
                QMessageBox.warning(dlg, "Error", str(e))
        
        sell_btn.clicked.connect(do_sell)
        cancel_btn.clicked.connect(dlg.close)
        dlg.exec()
    
    def on_sell_trainset_from_rolling_stock(self, trainset, player):
        """Sell a trainset directly from the rolling stock display"""
        try:
            current_year = self.operations.get_year()
            original_price = trainset.get_price(current_year)
            sale_price = original_price // 2
            
            reply = QMessageBox.question(
                self,
                "Confirm Sale",
                f"Sell this trainset for ${fmt_money(sale_price)} (half of ${fmt_money(original_price)})?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            )
            
            if reply == QMessageBox.StandardButton.Yes:
                result = self.operations.submit_move(player, 'sell_trainset', trainset=trainset)
                self.add_message(f"Trainset sold for ${fmt_money(result['sale_price'])}.")
                QMessageBox.information(
                    self,
                    "Trainset Sold",
                    f"Trainset sold for ${fmt_money(result['sale_price'])} (half of ${fmt_money(result['original_price'])}).\n"
                    f"New balance: ${fmt_money(result['new_money'])}"
                )
                self.DisplayMarketplaceInfo()
                self._refresh_assets_now('DisplayRollingStockInfo', player)
                self.update_status_bar()
        except Exception as e:
            QMessageBox.warning(self, "Error", str(e))
    
    def on_sell_spare_road_water_vehicle(self, vehicle, player):
        """Sell a spare bus, ferry or boat from the rolling stock display."""
        try:
            original_price = int(vehicle.get_price(self.operations.get_year()))
            name = getattr(vehicle, 'name', 'vehicle')
            reply = QMessageBox.question(
                self, "Confirm Sale",
                f"Sell one {name} for ${fmt_money(original_price // 2)} (half of ${fmt_money(original_price)})?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if reply != QMessageBox.StandardButton.Yes:
                return
            result = self.operations.submit_move(player, 'sell_vehicle', vehicle=vehicle)
            self.add_message(f"{name} sold for ${fmt_money(result['sale_price'])}.")
        except Exception as e:
            QMessageBox.warning(self, "Error", str(e))
        self._refresh_assets_now('DisplayRollingStockInfo', player)
        self.refresh_all_displays()

    def on_sell_locomotive_from_rolling_stock(self, locomotive, player):
        """Sell a locomotive directly from the rolling stock display"""
        try:
            current_year = self.operations.get_year()
            original_price = locomotive.get_price(current_year)
            sale_price = original_price // 2
            
            reply = QMessageBox.question(
                self,
                "Confirm Sale",
                f"Sell this locomotive for ${fmt_money(sale_price)} (half of ${fmt_money(original_price)})?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            )
            
            if reply == QMessageBox.StandardButton.Yes:
                result = self.operations.submit_move(player, 'sell_locomotive', locomotive=locomotive)
                QMessageBox.information(
                    self,
                    "Locomotive Sold",
                    f"Locomotive sold for ${fmt_money(result['sale_price'])} (half of ${fmt_money(result['original_price'])}).\n"
                    f"New balance: ${fmt_money(result['new_money'])}"
                )
                self.DisplayMarketplaceInfo()
                self._refresh_assets_now('DisplayRollingStockInfo', player)
                self.update_status_bar()
        except Exception as e:
            QMessageBox.warning(self, "Error", str(e))
    
    def on_create_trainset_from_locomotive(self, locomotive, player):
        """Open create trainset dialog with this locomotive pre-selected"""
        railcars = getattr(player, 'railcars', [])
        can_have_cars = getattr(locomotive, 'can_have_railcars', True)
        if can_have_cars and not railcars:
            QMessageBox.information(self, "Create Trainset", "You have no railcars to add. Buy some from the marketplace first.")
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Create Trainset")
        dlg.setGeometry(200, 200, 500, 400)
        layout = QVBoxLayout()
        layout.addWidget(QLabel(f"Locomotive: {getattr(locomotive, 'name', 'Unknown')}"))
        if can_have_cars:
            layout.addWidget(QLabel("Select Railcars (hold Ctrl to select multiple):"))
            railcar_list = QListWidget()
            railcar_list.setSelectionMode(QListWidget.SelectionMode.MultiSelection)
            associated = getattr(locomotive, 'associated_railcar_name', None)
            for car in railcars:
                if associated and car.name != associated:
                    continue
                car_name = getattr(car, 'name', 'Unknown')
                cap = getattr(car, 'capacity', 0)
                railcar_list.addItem(f"{car_name} (Capacity: {cap})")
            layout.addWidget(railcar_list)
        else:
            railcar_list = None
            layout.addWidget(QLabel("(Self-contained unit, no railcars needed)"))
        btn_layout = QHBoxLayout()
        create_btn = QPushButton("Create")
        cancel_btn = QPushButton("Cancel")
        btn_layout.addWidget(create_btn)
        btn_layout.addWidget(cancel_btn)
        layout.addLayout(btn_layout)
        dlg.setLayout(layout)

        def do_create():
            selected_cars = []
            if can_have_cars and railcar_list:
                selected_items = railcar_list.selectedItems()
                if not selected_items:
                    QMessageBox.warning(dlg, "Error", "Please select at least one railcar.")
                    return
                selected_cars = [railcars[railcar_list.row(item)] for item in selected_items]
            try:
                result = self.operations.submit_move(player, 'assemble_trainset', locomotive=locomotive, railcars=selected_cars)
                self.add_message("Trainset created successfully.")
                QMessageBox.information(dlg, "Trainset Created", "Trainset created successfully!")
                dlg.close()
                self._refresh_assets_now('DisplayRollingStockInfo', player)
                self.update_status_bar()
            except Exception as e:
                QMessageBox.warning(dlg, "Error", str(e))

        create_btn.clicked.connect(do_create)
        cancel_btn.clicked.connect(dlg.close)
        dlg.exec()

    def on_assign_railcar_to_trainset(self, railcar, player):
        """Assign a railcar to an existing trainset"""
        trainsets = self.operations.get_player_trainsets(player)
        eligible = []
        for ts in trainsets:
            loco = getattr(ts, 'locomotive', None)
            if not loco or not getattr(loco, 'can_have_railcars', True):
                continue
            max_cars = getattr(loco, 'max_cars', None) or 10
            cars = self.operations.get_trainset_cars(ts)
            if len(cars) >= max_cars:
                continue
            associated = getattr(loco, 'associated_railcar_name', None)
            if associated and railcar.name != associated:
                continue
            eligible.append(ts)
        if not eligible:
            QMessageBox.information(self, "Assign to Trainset", "No trainsets can accept more railcars. Create a trainset first or your trainsets are at max capacity.")
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Assign Railcar to Trainset")
        layout = QVBoxLayout()
        layout.addWidget(QLabel(f"Select trainset for {getattr(railcar, 'name', 'Railcar')}:"))
        combo = QComboBox()
        for ts in eligible:
            loco_name = self.operations.get_trainset_locomotive_name(ts)
            cars = self.operations.get_trainset_cars(ts)
            cap = self.operations.get_trainset_capacity(ts)
            combo.addItem(f"{loco_name} ({len(cars)} cars, cap: {cap})", ts)
        layout.addWidget(combo)
        btn_layout = QHBoxLayout()
        assign_btn = QPushButton("Assign")
        cancel_btn = QPushButton("Cancel")
        btn_layout.addWidget(assign_btn)
        btn_layout.addWidget(cancel_btn)
        layout.addLayout(btn_layout)
        dlg.setLayout(layout)

        def do_assign():
            ts = combo.currentData()
            if not ts:
                return
            try:
                self.operations.submit_move(player, 'add_railcar', trainset=ts, railcar=railcar)
                QMessageBox.information(dlg, "Assigned", "Railcar added to trainset.")
                dlg.close()
                self._refresh_assets_now('DisplayRailcarsInfo', player)
                self._refresh_assets_now('DisplayRollingStockInfo', player)
            except Exception as e:
                QMessageBox.warning(dlg, "Error", str(e))

        assign_btn.clicked.connect(do_assign)
        cancel_btn.clicked.connect(dlg.close)
        dlg.exec()

    def on_sell_railcar_from_rolling_stock(self, railcar, player):
        """Sell a railcar directly from the rolling stock display"""
        try:
            current_year = self.operations.get_year()
            original_price = railcar.get_price(current_year)
            sale_price = original_price // 2
            
            reply = QMessageBox.question(
                self,
                "Confirm Sale",
                f"Sell this railcar for ${fmt_money(sale_price)} (half of ${fmt_money(original_price)})?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            )
            
            if reply == QMessageBox.StandardButton.Yes:
                result = self.operations.submit_move(player, 'sell_railcar', railcar=railcar)
                QMessageBox.information(
                    self,
                    "Railcar Sold",
                    f"Railcar sold for ${fmt_money(result['sale_price'])} (half of ${fmt_money(result['original_price'])}).\n"
                    f"New balance: ${fmt_money(result['new_money'])}"
                )
                self.DisplayMarketplaceInfo()
                self._refresh_assets_now('DisplayRailcarsInfo', player)
                self.update_status_bar()
        except Exception as e:
            QMessageBox.warning(self, "Error", str(e))
    
    def on_add_railcar_clicked(self):
        
        current_player = self.operations.get_current_player(self.current_player_index)
        if not current_player:
            QMessageBox.warning(self, "No Active Players", "No active players remaining.")
            return
        
        add_info = self.operations.get_add_railcar_info(current_player)
        trainsets = add_info['trainsets']
        railcars = add_info['railcars']
        
        if not trainsets:
            QMessageBox.information(self, "No Trainsets", "You don't have any trainsets to add railcars to.")
            return
        
        if not railcars:
            QMessageBox.information(self, "No Railcars", "You don't have any railcars. Buy some from the marketplace first.")
            return
        
        dlg = QDialog(self)
        dlg.setWindowTitle("Add Railcar to Trainset")
        dlg.setGeometry(200, 200, 500, 300)
        layout = QVBoxLayout()
        
        layout.addWidget(QLabel("Select Trainset:"))
        trainset_combo = QComboBox()
        for i, ts in enumerate(trainsets):
            loco_name = self.operations.get_trainset_locomotive_name(ts)
            num_cars = len(self.operations.get_trainset_cars(ts))
            # Get max cars from locomotive, or use default
            locomotive = self.operations.get_trainset_locomotive(ts)
            max_cars = locomotive.max_cars if locomotive and locomotive.max_cars is not None else 5
            loco = getattr(ts, 'locomotive', None)
            can_have_cars = getattr(loco, 'can_have_railcars', True) if loco else True
            if not can_have_cars:
                trainset_combo.addItem(f"Trainset {i+1}: {loco_name} (self-contained, no railcars)", ts)
            else:
                trainset_combo.addItem(f"Trainset {i+1}: {loco_name} ({num_cars}/{max_cars} cars)", ts)
        layout.addWidget(trainset_combo)
        
        layout.addWidget(QLabel("Select Railcar:"))
        railcar_combo = QComboBox()
        for i, car in enumerate(add_info['railcars']):
            car_name = self.operations.get_vehicle_name(car)
            capacity = self.operations.get_vehicle_capacity(car)
            railcar_combo.addItem(f"{car_name} (cap: {capacity})", car)
        layout.addWidget(railcar_combo)
        
        btn_layout = QHBoxLayout()
        add_btn = QPushButton("Add")
        cancel_btn = QPushButton("Cancel")
        btn_layout.addWidget(add_btn)
        btn_layout.addWidget(cancel_btn)
        layout.addLayout(btn_layout)
        
        dlg.setLayout(layout)
        
        def do_add():
            selected_trainset = trainset_combo.currentData()
            selected_railcar = railcar_combo.currentData()
            
            if not selected_trainset or not selected_railcar:
                QMessageBox.warning(dlg, "Error", "Please select both a trainset and a railcar.")
                return
            
            
            # Get max cars from locomotive, or use default
            locomotive = self.operations.get_trainset_locomotive(selected_trainset)
            max_cars = locomotive.max_cars if locomotive and locomotive.max_cars is not None else 5
            if len(self.operations.get_trainset_cars(selected_trainset)) >= max_cars:
                QMessageBox.warning(dlg, "Error", f"This trainset already has the maximum of {max_cars} railcars.")
                return
            
            
            try:
                result = self.operations.submit_move(current_player, 'add_railcar', trainset=selected_trainset, railcar=selected_railcar)
                QMessageBox.information(dlg, "Railcar Added",
                    f"Railcar added to trainset!\nNew capacity: {result['capacity']}\n"
                    f"Railcars: {result['cars_count']}/{max_cars}")
                dlg.close()
                self._refresh_assets_now('DisplayRailcarsInfo', current_player)
                self._refresh_assets_now('DisplayRollingStockInfo', current_player)
            except Exception as e:
                QMessageBox.warning(dlg, "Error", str(e))
        
        add_btn.clicked.connect(do_add)
        cancel_btn.clicked.connect(dlg.close)
        dlg.exec()
    
    def on_sell_to_historical_society_clicked(self):
        
        current_player = self.operations.get_current_player(self.current_player_index)
        if not current_player:
            QMessageBox.warning(self, "No Active Players", "No active players remaining.")
            return
        
        current_year = self.operations.get_year()
        eligible_items = self.operations.get_historical_society_items(current_player, current_year)
        
        if not eligible_items['trainsets'] and not eligible_items['locomotives']:
            QMessageBox.information(self, "No Eligible Items", 
                "You don't have any trainsets or locomotives that are over 100 years old to sell to the Historical Society.")
            return
        
        dlg = QDialog(self)
        dlg.setWindowTitle("Sell to Historical Society")
        dlg.setGeometry(200, 200, 600, 400)
        layout = QVBoxLayout()
        
        layout.addWidget(QLabel("Select item to sell (5x original price for items over 100 years old):"))
        item_combo = QComboBox()
        
        for item_info in eligible_items['trainsets']:
            item_combo.addItem(
                f"Trainset: {item_info['name']} ({item_info['years_old']} years old) - ${fmt_money(item_info['price'])}", 
                (item_info['type'], item_info['item'])
            )
        
        for item_info in eligible_items['locomotives']:
            item_combo.addItem(
                f"Locomotive: {item_info['name']} ({item_info['years_old']} years old) - ${fmt_money(item_info['price'])}", 
                (item_info['type'], item_info['item'])
            )
        
        layout.addWidget(item_combo)
        
        btn_layout = QHBoxLayout()
        sell_btn = QPushButton("Sell")
        cancel_btn = QPushButton("Cancel")
        btn_layout.addWidget(sell_btn)
        btn_layout.addWidget(cancel_btn)
        layout.addLayout(btn_layout)
        
        dlg.setLayout(layout)
        
        def do_sell():
            item_data = item_combo.currentData()
            if not item_data:
                QMessageBox.warning(dlg, "Error", "Please select an item to sell.")
                return
            
            item_type, item = item_data
            
            try:
                
                result = self.operations.submit_move(current_player, 'sell_to_historical_society', item=item, item_type=item_type)
                item_name = "Trainset" if item_type == 'trainset' else "Locomotive"
                QMessageBox.information(dlg, "Sold to Historical Society", 
                    f"{item_name} sold for ${fmt_money(result['price'])}!\nThe Historical Society appreciates preserving this piece of history.")
                dlg.close()
                
                self.DisplayMarketplaceInfo()
                self._refresh_assets_now('DisplayRollingStockInfo', current_player)
                self.update_status_bar()
            except Exception as e:
                QMessageBox.warning(dlg, "Error", str(e))
        
        sell_btn.clicked.connect(do_sell)
        cancel_btn.clicked.connect(dlg.close)
        dlg.exec()

    def DisplayMarketplaceInfo(self):
        try:
            if self.operations is None:
                return
            if not hasattr(self, 'player_tabs_dict') or not self.player_tabs_dict:
                return
            
            lines = self.operations.marketplace_get_available_lines()
            vehicles = self.operations.marketplace_get_available_vehicles()
            current_year = self.operations.get_year()
            
            if lines is None:
                lines = []
            if vehicles is None:
                vehicles = []

            groups = group_marketplace_listings(self.operations, lines, vehicles, current_year)
            line_groups = groups.line_groups
            trainset_groups = groups.trainset_groups
            loco_groups = groups.loco_groups
            ferry_groups = groups.ferry_groups
            horses_trolleys_groups = groups.horses_trolleys_groups
            bus_groups = groups.bus_groups
            railcar_groups = groups.railcar_groups
            
        
            for player_id, player_tabs_dict in self.player_tabs_dict.items():
                for_other_player = player_tabs_dict.get('for_other_player', False)
                marketplace_lines_layout = player_tabs_dict.get('marketplace_lines_layout')
                marketplace_trainsets_layout = player_tabs_dict.get('marketplace_trainsets_layout')
                marketplace_locomotives_layout = player_tabs_dict.get('marketplace_locomotives_layout')
                marketplace_ferries_layout = player_tabs_dict.get('marketplace_ferries_layout')
                marketplace_horses_trolleys_layout = player_tabs_dict.get('marketplace_horses_trolleys_layout')
                marketplace_buses_layout = player_tabs_dict.get('marketplace_buses_layout')
                marketplace_railcars_layout = player_tabs_dict.get('marketplace_railcars_layout')
                marketplace_resources_layout = player_tabs_dict.get('marketplace_resources_layout')
            
                if (
                    marketplace_lines_layout is None
                    or marketplace_trainsets_layout is None
                    or marketplace_locomotives_layout is None
                    or marketplace_ferries_layout is None
                    or marketplace_horses_trolleys_layout is None
                    or marketplace_buses_layout is None
                    or marketplace_railcars_layout is None
                    or marketplace_resources_layout is None
                ):
                    continue
            
            
                for layout in [marketplace_lines_layout, marketplace_trainsets_layout,
                          marketplace_locomotives_layout, marketplace_ferries_layout,
                          marketplace_horses_trolleys_layout, marketplace_buses_layout, marketplace_railcars_layout,
                          marketplace_resources_layout]:
                    while layout.count():
                        child = layout.takeAt(0)
                        if child.widget():
                            child.widget().deleteLater()
            
                players = self.operations.get_players()
                player = next((p for p in players if self.operations.get_player_id(p) == player_id), None)
            
                lines_label = QLabel("Available Lines:")
                marketplace_lines_layout.addWidget(lines_label)
                if line_groups:
                    for (line_name, seller), sale_items in line_groups.items():
                        total_qty = sum(si.get_quantity_available() for si in sale_items)
                        price = sale_items[0].get_price(current_year)  # This already includes sale discount
                        sale_item = sale_items[0]
                        sale_text = marketplace_sale_html_suffix(sale_item, current_year)
                        line_info = QLabel(f"• {line_name}: ${fmt_money(price)} (Qty: {total_qty}) | Seller: {seller}{sale_text}")
                        line_info.setTextFormat(Qt.TextFormat.RichText)
                        item_layout = QHBoxLayout()
                        item_layout.addWidget(line_info)
                        if total_qty > 0 and not for_other_player:
                            buy_button = QPushButton("Buy")
                            first_available = next(
                                (si for si in sale_items if si.get_quantity_available() > 0),
                                sale_items[0],
                            )
                            buy_button.clicked.connect(
                                lambda checked, si=first_available: self.buy_line_from_marketplace(si)
                            )
                            item_layout.addWidget(buy_button)
                        item_layout.addStretch()
                        item_widget = QWidget()
                        item_widget.setLayout(item_layout)
                        marketplace_lines_layout.addWidget(item_widget)
                else:
                    no_lines_label = QLabel("No lines available")
                    marketplace_lines_layout.addWidget(no_lines_label)
            
                marketplace_lines_layout.addStretch()
            
                if player is not None and not for_other_player:
                    self._add_favorite_trainsets(marketplace_trainsets_layout, player)

                trainset_label = QLabel("Available Trainsets:")
                marketplace_trainsets_layout.addWidget(trainset_label)
            
                if trainset_groups:
                        for (loco_name, num_cars, capacity, seller), sale_items in trainset_groups.items():
                            total_qty = sum(si.get_quantity_available() for si in sale_items)
                            sale_item = sale_items[0]
                            price = self.operations.vehicle_purchase_price(sale_item, player, current_year)
                            sale_text = marketplace_sale_html_suffix(sale_item, current_year)
                            item_layout = QHBoxLayout()
                            trainset_item = sale_item.get_item()
                            quality_info = ""
                            from vehicle import Locomotive as LocomotiveClass
                            from qt_auxilliary import marketplace_fuel_text
                            if isinstance(trainset_item, LocomotiveClass):
                                speed = getattr(trainset_item, 'speed', 'N/A')
                                quality_info = f" | Speed: {speed} mph{marketplace_fuel_text(trainset_item)}"
                                item_info = QLabel(
                                    f"• Self-contained trainset ({loco_name}, cap={capacity}{quality_info}): "
                                    f"${fmt_money(price)} (Qty: {total_qty}) | Seller: {seller}{sale_text}"
                                )
                            else:
                                if hasattr(trainset_item, 'locomotive') and trainset_item.locomotive:
                                    loco = trainset_item.locomotive
                                    speed = getattr(loco, 'speed', 'N/A')
                                    quality_info = f" | Speed: {speed} mph{marketplace_fuel_text(loco)}"
                                item_info = QLabel(
                                    f"• Trainset ({loco_name}, {num_cars} cars, cap={capacity}{quality_info}): "
                                    f"${fmt_money(price)} (Qty: {total_qty}) | Seller: {seller}{sale_text}"
                                )
                            item_info.setTextFormat(Qt.TextFormat.RichText)
                            item_layout.addWidget(item_info)
                            if total_qty > 0 and not for_other_player:
                                self._add_marketplace_quantity_buy(item_layout, sale_items, total_qty)
                            item_layout.addStretch()
                            item_widget = QWidget()
                            item_widget.setLayout(item_layout)
                            marketplace_trainsets_layout.addWidget(item_widget)
                else:
                    no_trainsets_label = QLabel("No trainsets available")
                    marketplace_trainsets_layout.addWidget(no_trainsets_label)
            
                marketplace_trainsets_layout.addStretch()
            
                loco_label = QLabel("Available Locomotives:")
                marketplace_locomotives_layout.addWidget(loco_label)
            
                if loco_groups:
                    for (item_name, seller), sale_items in loco_groups.items():
                        total_qty = sum(si.get_quantity_available() for si in sale_items)
                        sale_item = sale_items[0]
                        price = self.operations.vehicle_purchase_price(sale_item, player, current_year)
                        sale_text = marketplace_sale_html_suffix(sale_item, current_year)
                        item_layout = QHBoxLayout()
                        from qt_auxilliary import multiple_unit_listing_text
                        unit_text = multiple_unit_listing_text(self.operations, sale_item, current_year, player)
                        from qt_auxilliary import marketplace_fuel_text
                        fuel_text = marketplace_fuel_text(sale_item.get_item())
                        if unit_text:
                            item_info = QLabel(f"• {unit_text}{fuel_text} (Qty: {total_qty}) | Seller: {seller}{sale_text}")
                        else:
                            item_info = QLabel(f"• Locomotive ({item_name}): ${fmt_money(price)}{fuel_text} (Qty: {total_qty}) | Seller: {seller}{sale_text}")
                        item_info.setTextFormat(Qt.TextFormat.RichText)
                        item_layout.addWidget(item_info)
                        if total_qty > 0 and not for_other_player:
                            self._add_marketplace_quantity_buy(item_layout, sale_items, total_qty)
                        item_layout.addStretch()
                        item_widget = QWidget()
                        item_widget.setLayout(item_layout)
                        marketplace_locomotives_layout.addWidget(item_widget)
                
                marketplace_locomotives_layout.addStretch()
                if not loco_groups:
                    no_loco_label = QLabel("No locomotives available")
                    marketplace_locomotives_layout.addWidget(no_loco_label)
            
                ferry_label = QLabel("Available Ferries:")
                marketplace_ferries_layout.addWidget(ferry_label)
            
                if ferry_groups:
                    for (item_name, seller), sale_items in ferry_groups.items():
                        total_qty = sum(si.get_quantity_available() for si in sale_items)
                        sale_item = sale_items[0]
                        price = self.operations.vehicle_purchase_price(sale_item, player, current_year)
                        sale_text = marketplace_sale_html_suffix(sale_item, current_year)
                        item_layout = QHBoxLayout()
                        from qt_auxilliary import marketplace_fuel_text
                        item_info = QLabel(f"• Ferry ({item_name}): ${fmt_money(price)}{marketplace_fuel_text(sale_item.get_item())} (Qty: {total_qty}) | Seller: {seller}{sale_text}")
                        item_info.setTextFormat(Qt.TextFormat.RichText)
                        item_layout.addWidget(item_info)
                        if total_qty > 0 and not for_other_player:
                            self._add_marketplace_quantity_buy(item_layout, sale_items, total_qty)
                        item_layout.addStretch()
                        item_widget = QWidget()
                        item_widget.setLayout(item_layout)
                        marketplace_ferries_layout.addWidget(item_widget)
                
                marketplace_ferries_layout.addStretch()
                if not ferry_groups:
                    no_ferry_label = QLabel("No ferries available")
                    marketplace_ferries_layout.addWidget(no_ferry_label)
            
                horses_trolleys_label = QLabel("Available Horses & Trolleys:")
                marketplace_horses_trolleys_layout.addWidget(horses_trolleys_label)
            
                if horses_trolleys_groups:
                    for (item_name, seller), sale_items in horses_trolleys_groups.items():
                        total_qty = sum(si.get_quantity_available() for si in sale_items)
                        sale_item = sale_items[0]
                        price = self.operations.vehicle_purchase_price(sale_item, player, current_year)
                        sale_text = marketplace_sale_html_suffix(sale_item, current_year)
                        item_layout = QHBoxLayout()
                        from qt_auxilliary import marketplace_fuel_text
                        item_info = QLabel(f"• {item_name}: ${fmt_money(price)}{marketplace_fuel_text(sale_item.get_item())} (Qty: {total_qty}) | Seller: {seller}{sale_text}")
                        item_info.setTextFormat(Qt.TextFormat.RichText)
                        item_layout.addWidget(item_info)
                        if total_qty > 0 and not for_other_player:
                            self._add_marketplace_quantity_buy(item_layout, sale_items, total_qty)
                        item_layout.addStretch()
                        item_widget = QWidget()
                        item_widget.setLayout(item_layout)
                        marketplace_horses_trolleys_layout.addWidget(item_widget)
                
                marketplace_horses_trolleys_layout.addStretch()
                if not horses_trolleys_groups:
                    no_horses_trolleys_label = QLabel("No horses or trolleys available")
                    marketplace_horses_trolleys_layout.addWidget(no_horses_trolleys_label)
            
                buses_label = QLabel("Available Buses:")
                marketplace_buses_layout.addWidget(buses_label)
            
                if bus_groups:
                    for (item_name, seller), sale_items in bus_groups.items():
                        total_qty = sum(si.get_quantity_available() for si in sale_items)
                        sale_item = sale_items[0]
                        price = self.operations.vehicle_purchase_price(sale_item, player, current_year)
                        sale_text = marketplace_sale_html_suffix(sale_item, current_year)
                        item_layout = QHBoxLayout()
                        from qt_auxilliary import marketplace_fuel_text
                        item_info = QLabel(f"• {item_name} ({sale_item.get_item().capacity} seats, {sale_item.get_item().average_speed:g} mph): ${fmt_money(price)}{marketplace_fuel_text(sale_item.get_item())} (Qty: {total_qty}) | Seller: {seller}{sale_text}")
                        item_info.setTextFormat(Qt.TextFormat.RichText)
                        item_layout.addWidget(item_info)
                        if total_qty > 0 and not for_other_player:
                            self._add_marketplace_quantity_buy(item_layout, sale_items, total_qty)
                        item_layout.addStretch()
                        item_widget = QWidget()
                        item_widget.setLayout(item_layout)
                        marketplace_buses_layout.addWidget(item_widget)
                
                marketplace_buses_layout.addStretch()
                if not bus_groups:
                    no_buses_label = QLabel("No buses available")
                    marketplace_buses_layout.addWidget(no_buses_label)
            
                railcar_label = QLabel("Available Railcars:")
                marketplace_railcars_layout.addWidget(railcar_label)
            
                if railcar_groups:
                        for (item_name, capacity, seller), sale_items in railcar_groups.items():
                            total_qty = sum(si.get_quantity_available() for si in sale_items)
                            sale_item = sale_items[0]
                            price = self.operations.vehicle_purchase_price(sale_item, player, current_year)
                            sale_text = marketplace_sale_html_suffix(sale_item, current_year)
                            item_layout = QHBoxLayout()
                            item_info = QLabel(f"• Railcar ({item_name}, cap={capacity}): ${fmt_money(price)} (Qty: {total_qty}) | Seller: {seller}{sale_text}")
                            item_info.setTextFormat(Qt.TextFormat.RichText)
                            item_layout.addWidget(item_info)
                            if total_qty > 0 and not for_other_player:
                                self._add_marketplace_quantity_buy(item_layout, sale_items, total_qty)
                            item_layout.addStretch()
                            item_widget = QWidget()
                            item_widget.setLayout(item_layout)
                            marketplace_railcars_layout.addWidget(item_widget)
                
                marketplace_railcars_layout.addStretch()
                if not railcar_groups:
                    no_railcar_label = QLabel("No railcars available")
                    marketplace_railcars_layout.addWidget(no_railcar_label)
            
                resources_label = QLabel("Current Resource Costs (per train-hour each vehicle runs on its line's timetable):")
                marketplace_resources_layout.addWidget(resources_label)
            
                resource_costs = self.operations.get_resource_costs(current_year)
                for resource_name, cost in sorted(resource_costs.items()):
                    cost_text = f"${cost:,.2f}" if cost > 0 else "Free"
                    resource_info = QLabel(f"• {resource_name}: {cost_text}")
                    marketplace_resources_layout.addWidget(resource_info)
                from game_presets import train_hour_flat_rates
                marketplace_resources_layout.addWidget(QLabel("\nPlus, for every vehicle whatever it burns (per train-hour):"))
                for item_name, cost in train_hour_flat_rates(current_year).items():
                    marketplace_resources_layout.addWidget(QLabel(f"• {item_name}: ${cost:,.2f}"))
            
                info_label = QLabel("\nNote: Resource costs change historically and are updated each year.")
                info_label.setWordWrap(True)
                marketplace_resources_layout.addWidget(info_label)
                marketplace_resources_layout.addStretch()
            
        except Exception as e:
            import traceback
            logger.error("Error in DisplayMarketplaceInfo: %s", e)
            traceback.print_exc()

    def ViewMarketplaceButton(self):
        
        pass

    def view_marketplace_button_clicked(self):
        self.DisplayMarketplaceInfo()

    # Marketplace sections shown for each Assets section ('all' shows every one).
    _MARKETPLACE_SECTIONS = {
        'lines': ("Lines",),
        'rolling_stock': ("Trainsets", "Locomotives", "Railcars", "Ferries", "Horses & Trolleys", "Buses", "Resources"),
    }

    def _open_marketplace_popup(self, player_id=None, section: str = 'all') -> None:
        """Open the marketplace in a pop-up window showing only the items for one Assets section
        ('lines' or 'rolling_stock'; 'all' shows everything)."""
        if player_id is None:
            player_id = self.current_player_index
        d = self.player_tabs_dict.get(player_id) or {}
        market = d.get('marketplace_tab')
        subtabs = d.get('marketplace_tabs')
        if market is None or subtabs is None:
            return
        dlg = d.get('marketplace_dialog')
        if dlg is None:
            dlg = QDialog(self)
            dlg.setMinimumSize(640, 480)
            layout = QVBoxLayout(dlg)
            layout.addWidget(market)
            close_btn = QPushButton("Close")
            close_btn.clicked.connect(dlg.close)
            layout.addWidget(close_btn)
            d['marketplace_dialog'] = dlg
        wanted = self._MARKETPLACE_SECTIONS.get(section)
        first = None
        for i in range(subtabs.count()):
            show = wanted is None or subtabs.tabText(i) in wanted
            subtabs.setTabVisible(i, show)
            if show and first is None:
                first = i
        if first is not None:
            subtabs.setCurrentIndex(first)
        titles = {'lines': "Marketplace: Lines", 'rolling_stock': "Marketplace: Rolling Stock"}
        dlg.setWindowTitle(titles.get(section, "Marketplace"))
        self.DisplayMarketplaceInfo()
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()
    
    def _add_worker_hire_row(self, layout, player, worker_type, note: str = ""):
        """'<Workers>: n  Hire [qty] $cost/yr [Hire]' row, so workers can be hired in the tab that uses them."""
        year = self.operations.get_year()
        rental = self.operations.get_player_worker_rental(player, worker_type.name)
        count = rental.quantity if rental else 0
        supply = self.operations.marketplace_get_worker_supply(worker_type.name)
        row = QHBoxLayout()
        row.addWidget(QLabel(f"{worker_type.name}s: {count}{note}"))
        row.addStretch()
        row.addWidget(QLabel("Hire:"))
        spin = QSpinBox()
        spin.setRange(1, max(1, min(100, supply)))
        row.addWidget(spin)
        cost_label = QLabel()
        row.addWidget(cost_label)

        def update_cost():
            cost = self.operations.calculate_worker_rental_cost(worker_type, spin.value(), year)
            cost_label.setText(f"${cost:,}/yr ({supply} available)")
        update_cost()
        spin.valueChanged.connect(update_cost)
        hire_btn = QPushButton(f"Hire {worker_type.name}s")
        hire_btn.setEnabled(supply > 0)
        hire_btn.setToolTip(f"Rent {worker_type.name}s from the marketplace's pool of workers.")
        hire_btn.clicked.connect(
            lambda _=False: self.on_rent_workers_clicked(worker_type, spin.value(), year, player=player)
        )
        row.addWidget(hire_btn)
        widget = QWidget()
        widget.setLayout(row)
        layout.addWidget(widget)
        return widget

    def on_rent_workers_clicked(self, worker_type, quantity: int, current_year: int, player=None):
        current_player = player or self.operations.get_current_player(self.current_player_index)
        if not current_player:
            QMessageBox.warning(self, "No Active Player", "No active player selected.")
            return
        
        available_supply = self.operations.marketplace_get_worker_supply(worker_type.name)
        
        if quantity > available_supply:
            QMessageBox.warning(self, "Insufficient Supply", 
                              f"Only {available_supply} {worker_type.name}(s) available. Requested: {quantity}.")
            return
        
        total_cost = self.operations.calculate_worker_rental_cost(worker_type, quantity, current_year)
        
        if self.operations.get_player_money(current_player) < total_cost:
            QMessageBox.warning(self, "Insufficient Funds", 
                              f"Not enough money. Need ${fmt_money(total_cost)} for {quantity} {worker_type.name}(s).")
            return
        
        try:
            self.operations.submit_move(current_player, 'rent_workers', worker_type=worker_type, quantity=quantity)
        except ValueError as e:
            QMessageBox.warning(self, "Cannot Hire Workers", str(e))
            return
        # Auto-assign construction workers if they were rented
        from worker import CONSTRUCTION_WORKER, LAWYER
        if worker_type.name == CONSTRUCTION_WORKER.name:
            self.operations.submit_move(current_player, 'auto_assign_workers')
        # Update every tab that shows these workers at once, before the modal dialog
        self.DisplayMarketplaceInfo()
        # (all of Assets at once, though the player has just clicked)
        for name in ('DisplayWorkersControls', 'DisplayRollingStockInfo', 'DisplayLinesControls'):
            self._refresh_assets_now(name, current_player)
        refresh_users = {
            CONSTRUCTION_WORKER.name: lambda: self.refresh_construction_tab(),
            LAWYER.name: lambda: self.DisplayLawInfo(current_player),
        }.get(worker_type.name)
        if refresh_users:
            refresh_users()
        self.update_status_bar()
        self.add_message(f"Rented {quantity} {worker_type.name}(s) for ${fmt_money(total_cost)}.")

        QMessageBox.information(self, "Workers Rented", 
                               f"Successfully rented {quantity} {worker_type.name}(s) for ${fmt_money(total_cost)} per year.")
    
    def on_fire_workers_clicked(self, player, worker_type):
        rental = self.operations.get_player_worker_rental(player, worker_type.name)
        if not rental or rental.quantity == 0:
            QMessageBox.information(self, "No Workers", f"No {worker_type.name}s to fire.")
            return
        
        current_year = self.operations.get_year()
        event_system = self.operations.get_event_system()
        worker_protection_active = current_year >= 1925
        
        if worker_protection_active:
            if rental.is_on_strike():
                QMessageBox.warning(
                    self, 
                    "Cannot Fire Workers", 
                    f"The Worker Protection Act (1925) prevents firing {worker_type.name}s who are on strike.\n\n"
                    f"You have {rental.quantity} {worker_type.name}s on strike for {rental.strike_turns_remaining} more turn(s).\n\n"
                    f"Before 1925, you could fire striking workers, but this is now illegal."
                )
                return
        
        max_fireable = self.operations.get_max_fireable_workers(player, worker_type.name)
        if max_fireable == 0:
            QMessageBox.information(
                self,
                "Cannot Fire",
                f"You cannot fire any {worker_type.name}s this turn (Worker Protection Act: at most half per turn, or none if on strike)."
            )
            return
        from worker import ENGINEER
        if worker_type.name == ENGINEER.name:
            assigned_count = self.operations.get_player_assigned_trainsets_count(player)
            current_count = rental.quantity
            
            if assigned_count > 0:
                dlg = QDialog(self)
                dlg.setWindowTitle(f"Fire {worker_type.name}s")
                dlg.setGeometry(200, 200, 400, 200)
                layout = QVBoxLayout()
                
                warning_text = f"You have {assigned_count} trainsets assigned to lines.\n"
                warning_text += f"You currently have {current_count} {worker_type.name}s.\n\n"
                if max_fireable < current_count:
                    warning_text += f"Worker Protection Act: you may fire at most {max_fireable} {worker_type.name}(s) per turn (half of your total).\n\n"
                warning_text += f"If you fire {worker_type.name}s, trainsets may be unassigned if there aren't enough {worker_type.name}s remaining."
                layout.addWidget(QLabel(warning_text))
                
                layout.addWidget(QLabel(f"How many {worker_type.name}s to fire?"))
                fire_spin = QSpinBox()
                fire_spin.setMinimum(1)
                fire_spin.setMaximum(max_fireable)
                fire_spin.setValue(1)
                layout.addWidget(fire_spin)
                
                btn_layout = QHBoxLayout()
                fire_btn = QPushButton("Fire")
                cancel_btn = QPushButton("Cancel")
                btn_layout.addWidget(fire_btn)
                btn_layout.addWidget(cancel_btn)
                layout.addLayout(btn_layout)
                
                dlg.setLayout(layout)
                
                def do_fire():
                    quantity_to_fire = fire_spin.value()
                    if quantity_to_fire > max_fireable:
                        QMessageBox.warning(dlg, "Cannot Fire", f"You may fire at most {max_fireable} {worker_type.name}(s) per turn.")
                        return
                    new_count = current_count - quantity_to_fire
                    if new_count < assigned_count:
                        unassign_count = assigned_count - new_count
                        reply = QMessageBox.question(
                            dlg, "Confirm Fire",
                            f"Firing {quantity_to_fire} {worker_type.name}s will leave only {new_count} {worker_type.name}s, "
                            f"but {assigned_count} trainsets are assigned. {unassign_count} trainset(s) will be unassigned.\n\n"
                            f"Continue?",
                            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
                        )
                        if reply != QMessageBox.StandardButton.Yes:
                            return
                    result = self.operations.submit_move(player, 'fire_workers', worker_type_name=worker_type.name, quantity=quantity_to_fire)
                    if not result['success']:
                        QMessageBox.warning(dlg, "Cannot Fire", result['message'])
                        return
                    QMessageBox.information(dlg, "Workers Fired", result['message'])
                    dlg.close()
                    self._refresh_assets_now('DisplayWorkersControls', player)
                    self.DisplayMarketplaceInfo()
                    self.update_status_bar()
                
                fire_btn.clicked.connect(do_fire)
                cancel_btn.clicked.connect(dlg.close)
                dlg.exec()
            else:
                
                dlg = QDialog(self)
                dlg.setWindowTitle(f"Fire {worker_type.name}s")
                dlg.setGeometry(200, 200, 400, 150)
                layout = QVBoxLayout()
                
                layout.addWidget(QLabel(f"You currently have {current_count} {worker_type.name}s."))
                if max_fireable < current_count:
                    layout.addWidget(QLabel(f"Worker Protection Act: you may fire at most {max_fireable} per turn."))
                layout.addWidget(QLabel(f"How many {worker_type.name}s to fire?"))
                fire_spin = QSpinBox()
                fire_spin.setMinimum(1)
                fire_spin.setMaximum(max_fireable)
                fire_spin.setValue(1)
                layout.addWidget(fire_spin)
                
                btn_layout = QHBoxLayout()
                fire_btn = QPushButton("Fire")
                cancel_btn = QPushButton("Cancel")
                btn_layout.addWidget(fire_btn)
                btn_layout.addWidget(cancel_btn)
                layout.addLayout(btn_layout)
                
                dlg.setLayout(layout)
                
                def do_fire():
                    quantity_to_fire = fire_spin.value()
                    result = self.operations.submit_move(player, 'fire_workers', worker_type_name=worker_type.name, quantity=quantity_to_fire)
                    if not result['success']:
                        QMessageBox.warning(dlg, "Cannot Fire", result['message'])
                        return
                    QMessageBox.information(dlg, "Workers Fired", result['message'])
                    dlg.close()
                    self._refresh_assets_now('DisplayWorkersControls', player)
                    self.DisplayMarketplaceInfo()
                    self.update_status_bar()
                
                fire_btn.clicked.connect(do_fire)
                cancel_btn.clicked.connect(dlg.close)
                dlg.exec()
        else:
            
            current_count = rental.quantity
            dlg = QDialog(self)
            dlg.setWindowTitle(f"Fire {worker_type.name}s")
            dlg.setGeometry(200, 200, 400, 150)
            layout = QVBoxLayout()
            
            layout.addWidget(QLabel(f"You currently have {current_count} {worker_type.name}s."))
            if max_fireable < current_count:
                layout.addWidget(QLabel(f"Worker Protection Act: you may fire at most {max_fireable} per turn."))
            layout.addWidget(QLabel(f"How many {worker_type.name}s to fire?"))
            fire_spin = QSpinBox()
            fire_spin.setMinimum(1)
            fire_spin.setMaximum(max_fireable)
            fire_spin.setValue(1)
            layout.addWidget(fire_spin)
            
            btn_layout = QHBoxLayout()
            fire_btn = QPushButton("Fire")
            cancel_btn = QPushButton("Cancel")
            btn_layout.addWidget(fire_btn)
            btn_layout.addWidget(cancel_btn)
            layout.addLayout(btn_layout)
            
            dlg.setLayout(layout)
            
            def do_fire():
                quantity_to_fire = fire_spin.value()
                result = self.operations.submit_move(player, 'fire_workers', worker_type_name=worker_type.name, quantity=quantity_to_fire)
                if not result['success']:
                    QMessageBox.warning(dlg, "Cannot Fire", result['message'])
                    return
                QMessageBox.information(dlg, "Workers Fired", result['message'])
                dlg.close()
                self._refresh_assets_now('DisplayWorkersControls', player)
                self.DisplayMarketplaceInfo()
                self.update_status_bar()
            
            fire_btn.clicked.connect(do_fire)
            cancel_btn.clicked.connect(dlg.close)
            dlg.exec()

    
    def _build_map_overview_text(self, game_map) -> str:
        """Build sidebar map overview text without regenerating map HTML."""
        return build_map_overview_text(self.operations, game_map)

    def _update_map_sidebars(self, map_info_text: str) -> None:
        """Update map sidebar text and line combos without reloading map HTML."""
        if not hasattr(self, 'player_tabs_dict') or not self.player_tabs_dict:
            return
        first_value = next(iter(self.player_tabs_dict.values()))
        if not isinstance(first_value, dict):
            return
        for player_id, player_tabs_dict in self.player_tabs_dict.items():
            map_info_text_widget = player_tabs_dict.get('map_info_text')
            if map_info_text_widget:
                map_info_text_widget.setText(map_info_text)
            owned_with_queue = player_owned_line_combo_entries(self.operations, player_id)
            owned_only = player_owned_line_combo_entries(
                self.operations, player_id, include_build_queue=False,
            )
            for combo_key, entries in (
                ('station_line_combo', owned_with_queue),
                ('extend_line_combo', owned_with_queue),
                ('duplicate_line_combo', owned_only),
                ('sell_segment_combo', owned_only),
                ('sell_line_combo', owned_only),
            ):
                combo = player_tabs_dict.get(combo_key)
                if combo is None:
                    continue
                selected = combo.currentText()
                combo.blockSignals(True)
                combo.clear()
                combo.addItem("Select line...")
                for line_name, line_obj in entries:
                    combo.addItem(line_name, line_obj)
                # Keep the player's selection when the line is still in the list.
                keep = combo.findText(selected) if selected else -1
                combo.setCurrentIndex(keep if keep >= 0 else 0)
                combo.blockSignals(False)

    def _grid_point_to_map_latlon(self, x: float, y: float, game_map) -> list | None:
        """Convert one grid point to [lat, lon] for map overlay / extension preview."""
        return grid_point_to_map_latlon(x, y, game_map)

    def _extension_attach_latlon_endpoints(self, line_name: str, game_map) -> tuple[list | None, list | None]:
        """Lat/lon attach endpoints for extension preview (combined built + pending route)."""
        if not self.operations or not line_name:
            return (None, None)
        start, end = self.operations.get_extension_attach_endpoints(line_name)
        if start is None or end is None:
            return (None, None)
        attach_start = self._grid_point_to_map_latlon(start[0], start[1], game_map)
        attach_end = self._grid_point_to_map_latlon(end[0], end[1], game_map)
        return (attach_start, attach_end)

    def _apply_extension_attach_endpoints_to_line_entry(self, entry: dict, line_name: str, game_map) -> None:
        """Add attach_start/attach_end (lat/lon) from combined route for extension preview."""
        attach_start, attach_end = self._extension_attach_latlon_endpoints(line_name, game_map)
        if attach_start and attach_end:
            entry['attach_start'] = attach_start
            entry['attach_end'] = attach_end

    def _grid_route_to_map_line_points(self, route, game_map, min_lat, max_lat, min_lon, max_lon) -> list:
        """Convert a grid-coordinate route to clipped [lat, lon] points for map overlay."""
        return grid_route_to_map_line_points(route, game_map, min_lat, max_lat, min_lon, max_lon)

    def _build_map_lines_overlay_data(self, game_map) -> list:
        """Build line overlay data for lightweight map refresh after line creation."""
        view = compute_map_view_config(game_map)
        min_lat, max_lat = view.min_lat, view.max_lat
        min_lon, max_lon = view.min_lon, view.max_lon

        lines_data = []
        if self.operations is None:
            return lines_data

        attach_endpoints_applied = set()
        for entry in self.operations.get_lines_for_map_display():
            route = entry.get('points') or []
            if len(route) < 2:
                continue
            line_points = self._grid_route_to_map_line_points(
                route, game_map, min_lat, max_lat, min_lon, max_lon,
            )
            if len(line_points) < 2:
                continue
            player = entry.get('player')
            abandoned = bool(entry.get('abandoned'))
            if abandoned or player is None or self.operations.is_player_eliminated(player):
                owner_id = -1
            else:
                owner_id = self.operations.get_player_id(player)
            line_name = entry.get('name', '')
            overlay = {
                'name': line_name,
                'points': line_points,
                'under_construction': bool(entry.get('under_construction')),
                'owner_id': owner_id,
                'line_type': entry.get('line_type', 'train'),
            }
            if abandoned:
                overlay['abandoned'] = True
            if entry.get('damaged'):
                overlay['damaged'] = True
            if entry.get('line_damaged'):
                overlay['line_damaged'] = True
            if abandoned:
                pass  # no longer run: no ridership, schedule or extension tools
            elif line_name and not overlay['under_construction']:
                line_obj = self.operations.get_map_lines().get(line_name)
                if line_obj is not None:
                    popup = dict(self.operations.get_line_last_year_display_stats(line_obj))
                    if hasattr(line_obj, 'schedule'):
                        popup['schedule_display'] = self.operations.get_line_schedule_display(line_obj)
                    overlay.update(self._frozen_line_popup(line_name, popup))
            lines_data.append(overlay)
            if (
                line_name
                and not overlay['under_construction']
                and not abandoned
                and line_name not in attach_endpoints_applied
            ):
                self._apply_extension_attach_endpoints_to_line_entry(overlay, line_name, game_map)
                attach_endpoints_applied.add(line_name)
        return lines_data

    def _refresh_after_ai_turns(self) -> None:
        """Map pop-ups and the Finance forecast, once every AI has finished its turn."""
        if not self.operations:
            return
        if self._ai_turns_running():
            QTimer.singleShot(300, self._refresh_after_ai_turns)
            return
        self._refresh_map_overlays()
        self.update_status_bar()   # (AI lawsuits, fines and purchases change companies' money)
        self.DisplayFinanceTab()

    def _ai_turns_running(self) -> bool:
        """True while AI companies are taking their turns in this window (in-year or at year end)."""
        try:
            thread = getattr(self, '_ai_in_year_thread', None)
            in_year = thread is not None and thread.isRunning()
            return in_year or bool(getattr(self, '_advance_year_in_progress', False))
        except RuntimeError:  # (a window whose Qt setup never ran, e.g. in tests)
            return False

    def _frozen_line_popup(self, line_name: str, popup: dict) -> dict:
        """Line pop-up figures, held as they were while AI turns run (they update once every AI
        has finished): redrawing a line mid-turn changed or closed an open pop-up. A finished
        year's figures (a new last_year) replace the held ones at once."""
        if not self._ai_turns_running():
            self._line_popup_snapshot = None
            return popup
        snapshot = getattr(self, '_line_popup_snapshot', None)
        if snapshot is None:
            snapshot = self._line_popup_snapshot = {}
        held = snapshot.get(line_name)
        if held is None or held.get('last_year') != popup.get('last_year'):
            snapshot[line_name] = popup
        return snapshot[line_name]

    def _build_map_stations_overlay_data(self, game_map) -> list:
        """Build station overlay data for lightweight map refresh."""
        if not self.operations:
            return []
        current_player = None
        try:
            current_player = self.operations.get_current_player(self.current_player_index)
        except Exception:
            pass
        return self._with_station_owners(
            self.operations.get_stations_for_map_display(game_map, current_player=current_player))

    def _with_station_owners(self, stations: list) -> list:
        """Add each station's owner (the owner of its first line, -1 for none or a company that is
        out) so the map colours it like that company's lines."""
        lines = {}
        try:
            for entry in self.operations.get_lines_for_map_display():
                player = entry.get('player')
                if player is not None and not entry.get('abandoned') and not self.operations.is_player_eliminated(player):
                    lines[entry.get('name')] = self.operations.get_player_id(player)
        except Exception:
            pass
        for station in stations or []:
            owners = [lines[n] for n in station.get('line_names') or [] if n in lines]
            station['owner_id'] = owners[0] if owners else -1
            # Every company whose lines use it: the map key hides the station once all are hidden.
            station['owner_ids'] = sorted(set(owners))
        return stations

    def _invalidate_all_map_web_views(self) -> None:
        """Tell Leaflet to recalculate map size after the window or map pane resizes."""
        if not hasattr(self, 'player_tabs_dict') or not self.player_tabs_dict:
            return
        for player_id, player_tabs_dict in self.player_tabs_dict.items():
            if not isinstance(player_tabs_dict, dict):
                continue
            web_view = player_tabs_dict.get(f'map_web_view_{player_id}')
            if not web_view:
                continue
            page = self._safe_get_webview_page(web_view)
            if page:
                page.runJavaScript(_MAP_ENSURE_VISIBLE_JS)

    def _refresh_map_stations_overlay(self) -> None:
        """Redraw station markers on existing map webviews without reloading HTML."""
        import json
        game_map = self.operations.get_map() if self.operations else None
        if not game_map or not hasattr(self, 'player_tabs_dict'):
            return
        stations_data = self._build_map_stations_overlay_data(game_map)
        stations_json = json.dumps(stations_data)
        special_json = json.dumps(self._map_special_locations_data(game_map))
        js = (
            f"if (window.refreshMapStations) {{ window.refreshMapStations({stations_json}); }}"
            f"if (window.refreshMapSpecialLocations) {{ window.refreshMapSpecialLocations({special_json}); }}"
            f"if (window.refreshMapStationPlaces) {{ window.refreshMapStationPlaces({json.dumps(station_place_labels(game_map))}); }}"
            f"if (window.setHistoricYear) {{ window.setHistoricYear({int(self.operations.get_year())}, {self._map_street_changes_json(game_map)}); }}"
        )
        for player_id, player_tabs_dict in self.player_tabs_dict.items():
            web_view = player_tabs_dict.get(f'map_web_view_{player_id}')
            if not web_view:
                continue
            page = self._safe_get_webview_page(web_view)
            if page:
                page.runJavaScript(js)

    def _on_refresh_map_clicked(self, _checked: bool = False) -> None:
        """Redraw the map's lines and stations and re-center the view (no page reload)."""
        self.DisplayMapInfo()
        game_map = self.operations.get_map() if self.operations else None
        if not game_map:
            return
        view = compute_map_view_config(game_map)
        # The statement must not end on setView's return value (the whole map object):
        # returning it to Python froze the page.
        js = (
            "if (window.mapInstance) { window.mapInstance.setView("
            f"[{view.view_center_lat}, {view.view_center_lon}], {view.zoom_level}); }} void 0;"
        )
        for player_id, player_tabs_dict in self.player_tabs_dict.items():
            page = self._safe_get_webview_page(player_tabs_dict.get(f'map_web_view_{player_id}'))
            if page:
                page.runJavaScript(js)

    def _refresh_map_overlays(self) -> None:
        """Redraw lines, stations and people on existing map webviews without reloading HTML."""
        self._refresh_map_lines_overlay()
        self._refresh_map_stations_overlay()
        self._refresh_map_population_overlay()
        self._invalidate_all_map_web_views()

    def _refresh_map_population_overlay(self) -> None:
        """Give the existing map webviews the people of every place as they are now (when they changed)."""
        import json
        game_map = self.operations.get_map() if self.operations else None
        if not game_map or not hasattr(self, 'player_tabs_dict'):
            return
        if hasattr(self, 'view_show_population_action') and not self.view_show_population_action.isChecked():
            return
        now = hash(frozenset((game_map.population or {}).items()))
        js = None
        for player_id, player_tabs_dict in self.player_tabs_dict.items():
            web_view = player_tabs_dict.get(f'map_web_view_{player_id}')
            page = self._safe_get_webview_page(web_view) if web_view else None
            if not page or player_tabs_dict.get('map_people_shown') == (id(web_view), now):
                continue
            if js is None:
                view = compute_map_view_config(game_map)
                points = filter_population_within_bounds(
                    self.operations.get_population_points_for_display(game_map),
                    view.min_lat, view.max_lat, view.min_lon, view.max_lon)
                js = "window.refreshMapPopulation ? window.refreshMapPopulation({}) : false;".format(json.dumps(
                    [[p['grid_x'], p['grid_y'], int(p['pop']), round(p['lat'], 6), round(p['lon'], 6)] for p in points],
                    separators=(',', ':')))

            def shown(done, tabs=player_tabs_dict, key=(id(web_view), now)):
                if done:             # (not while the page still loads: the next refresh tries again)
                    tabs['map_people_shown'] = key
            page.runJavaScript(js, shown)

    def _refresh_map_lines_overlay(self) -> None:
        """Redraw line polylines on existing map webviews without reloading HTML."""
        import json
        game_map = self.operations.get_map() if self.operations else None
        if not game_map or not hasattr(self, 'player_tabs_dict'):
            return
        lines_data = self._build_map_lines_overlay_data(game_map)
        if hasattr(self, 'view_show_lines_action') and not self.view_show_lines_action.isChecked():
            lines_data = []
        lines_json = json.dumps(lines_data)
        names_json = json.dumps(self._map_player_names())
        js = (f"if (window.setMapPlayerNames) {{ window.mapPlayerNames = {names_json}; }}"
              f"if (window.refreshMapLines) {{ window.refreshMapLines({lines_json}); }}")
        for player_id, player_tabs_dict in self.player_tabs_dict.items():
            web_view = player_tabs_dict.get(f'map_web_view_{player_id}')
            if not web_view:
                continue
            page = self._safe_get_webview_page(web_view)
            if page:
                page.runJavaScript(js)

    def _expand_station_from_map(self, station_name: str, line_name: str, lat=None, lon=None) -> None:
        """Station popup "Serve <line> here": make the station also serve a nearby line."""
        ops = self.operations
        player = ops.get_current_player(self.current_player_index) if ops else None
        if player is None or not station_name or not line_name:
            return
        candidates = [
            st for st in (getattr(ops.get_map(), 'stations', None) or [])
            if getattr(st, 'name', None) == station_name
        ]
        if not candidates:
            QMessageBox.warning(self, "Station Not Found", f"Could not find station '{station_name}'.")
            return
        station = candidates[0]
        if len(candidates) > 1 and lat is not None and lon is not None:
            try:
                gx, gy = ops.convert_click_to_grid(float(lat), float(lon))
                station = min(candidates, key=lambda st: (st.get_x() - gx) ** 2 + (st.get_y() - gy) ** 2)
            except (TypeError, ValueError):
                pass
        cost = ops.station_line_expansion_cost(station, line_name)
        answer = QMessageBox.question(
            self, "Serve Line at Station",
            f"Have {line_name} stop at {station_name}?\n\nCost: ${cost:,}",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            result = ops.submit_move(player, 'expand_station', station=station, line_name=line_name)
        except ValueError as e:
            result = {'success': False, 'message': str(e)}
        if not result.get('success'):
            QMessageBox.warning(self, "Cannot Serve Line", result.get('message', "This line cannot stop here."))
            return
        self._refresh_after_human_line_build()

    def _stop_serving_station_from_map(self, station_name: str, line_name: str, lat=None, lon=None) -> None:
        """Station popup "Stop serving <line> here": the line passes a station it shares without stopping."""
        ops = self.operations
        player = ops.get_current_player(self.current_player_index) if ops else None
        if player is None or not line_name or lat is None or lon is None:
            return
        gx, gy = ops.convert_click_to_grid(float(lat), float(lon))
        line = (ops.get_map_lines() or {}).get(line_name)
        stops = list(line.get_stations() or []) if line is not None else []
        station = min(stops, key=lambda st: (st.get_x() - gx) ** 2 + (st.get_y() - gy) ** 2, default=None)
        if station is None or abs(station.get_x() - gx) > 0.01 or abs(station.get_y() - gy) > 0.01:
            QMessageBox.warning(self, "Station Not Found", f"{line_name} does not stop at '{station_name}'.")
            return
        warning = ("\n\nIt would have fewer than two stations left and carry nobody until it gets another."
                   if len(stops) <= 2 else "")
        answer = QMessageBox.question(
            self, "Stop Serving Line", f"Have {line_name} stop calling at {station.name}?{warning}")
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            if list(station.get_line_names() or []) == [line_name]:   # (a merged hub's stop of its own)
                result = ops.submit_move(player, 'close_station', station=station)
                if isinstance(result, dict) and result.get('success') is False:
                    raise ValueError(result.get('message') or 'This line cannot leave the station.')
            else:
                ops.submit_move(player, 'modify_station_lines', station=station, add=[], remove=[line_name])
        except ValueError as e:
            QMessageBox.warning(self, "Cannot Stop Serving Line", str(e))
            return
        self.add_message(f"{line_name} no longer stops at {station.name}.")
        self._refresh_after_human_line_build()

    def _refresh_after_human_line_build(self) -> None:
        """Update UI after line build without regenerating full OSM map HTML (avoids WebEngine OOM)."""
        if not self.operations:
            return
        game_map = self.operations.get_map()
        if not game_map:
            return
        # Each step on its own: one failing must not stop the map or the Construction tab
        # from showing a new build.
        steps = (
            ('map overlays', self._refresh_map_overlays),
            ('construction tab', getattr(self, 'refresh_construction_tab', None)),
            ('map sidebars', lambda: self._update_map_sidebars(self._build_map_overview_text(game_map))),
            ('status bar', getattr(self, 'update_status_bar', None)),
            ('lines controls', lambda: self.DisplayLinesControls(
                self.operations.get_current_player(self.current_player_index))),
        )
        for label, step in steps:
            if step is None:
                continue
            try:
                step()
            except Exception:
                logger.exception("Refreshing %s after a build failed", label)

    def _suggest_station_name(self, grid_x: float, grid_y: float, line_name: str = None) -> str:
        """Default name for a new station: cross-streets or neighbourhood, else its grid position."""
        fallback = f"Station at ({int(grid_x)}, {int(grid_y)})"
        try:
            game_map = self.operations.get_map()
            preset_name = getattr(game_map, 'map_preset_name', None)
            if not preset_name:
                return fallback
            existing = {getattr(st, 'name', None) for st in (getattr(game_map, 'stations', None) or [])}
            for build in self.operations.get_build_queue():
                if build.get('type') == 'station':
                    existing.add((build.get('data') or {}).get('name'))
            existing.discard(None)
            from map_preset_loader import resolve_geography_station_name
            name = resolve_geography_station_name(
                preset_name, grid_x, grid_y, game_map,
                current_year=self.operations.get_year(), line_name=line_name, existing_names=existing,
            )
            return name or fallback
        except Exception:
            return fallback

    def _player_line_names_including_queued(self, player_id) -> list:
        """Player's lines as listed in the map sidebar: built lines plus lines under construction."""
        if not self.operations:
            return []
        return [name for name, _obj in player_owned_line_combo_entries(self.operations, player_id)]

    def _answer_snap_requests(self, player_id, result) -> None:
        """Snap to streets: for each point the map asked about, tell it the nearest point on a
        street and the street route to it from the point before (window.applySnapResult)."""
        import json
        try:
            requests = json.loads(result) if isinstance(result, str) else (result or [])
        except (TypeError, ValueError):
            return
        if not requests or not self.operations:
            return
        d = self.player_tabs_dict.get(player_id) or {}
        page = self._safe_get_webview_page(d.get(f'map_web_view_{player_id}'))
        if not page:
            return
        ops = self.operations
        game_map = ops.get_map()
        for req in requests:
            try:
                point = ops.convert_latlon_points_to_grid([[req['lat'], req['lng']]])[0]
                prev = ops.convert_latlon_points_to_grid([req['prev']])[0] if req.get('prev') else None
                answer = ops.snap_point_to_street(point, prev=prev, prev_snapped=bool(req.get('prevSnapped')),
                                                  extending=req.get('extending') or None)
                lat, lon = self._grid_point_to_map_latlon(answer['point'][0], answer['point'][1], game_map)
                path = [self._grid_point_to_map_latlon(x, y, game_map) for x, y in answer['path']]
            except Exception:
                logger.debug("snap to streets failed for %s", req, exc_info=True)
                lat, lon, path = req.get('lat'), req.get('lng'), []
            page.runJavaScript(
                f"if (window.applySnapResult) {{ window.applySnapResult({int(req.get('id', 0))}, "
                f"{float(lat)!r}, {float(lon)!r}, {json.dumps(path)}); }} void 0;")

    def _set_map_snap_to_streets(self, player_id, on=None) -> None:
        """Tell the player's map whether new route points snap to streets (``on`` None: the
        sidebar switch's current setting)."""
        d = self.player_tabs_dict.get(player_id) or {}
        check = d.get('snap_streets_check')
        if on is None:
            on = bool(check.isChecked()) if check is not None else False
        page = self._safe_get_webview_page(d.get(f'map_web_view_{player_id}'))
        if page:
            page.runJavaScript(f"if (window.setSnapToStreets) {{ window.setSnapToStreets({'true' if on else 'false'}); }} void 0;")

    def _start_line_extension_from_popup(self, player_tabs_dict: dict, line_name: str) -> None:
        """Start the sidebar extend flow for a line chosen from its map popup."""
        combo = player_tabs_dict.get('extend_line_combo')
        extend_btn = player_tabs_dict.get('extend_line_btn')
        if combo is None or extend_btn is None:
            return
        idx = combo.findText(line_name)
        if idx < 0 and self.operations:
            # The sidebar list can lag behind new builds; refresh it once.
            game_map = self.operations.get_map()
            if game_map is not None:
                self._update_map_sidebars(self._build_map_overview_text(game_map))
            idx = combo.findText(line_name)
        if idx < 0:
            QMessageBox.warning(self, "Cannot Extend Line", f"Line '{line_name}' is not available to extend.")
            return
        combo.setCurrentIndex(idx)
        player_tabs = player_tabs_dict.get('player_tabs')
        map_tab = player_tabs_dict.get('map_tab')
        if player_tabs is not None and map_tab is not None:
            map_tab_index = player_tabs.indexOf(map_tab)
            if map_tab_index >= 0 and player_tabs.currentIndex() != map_tab_index:
                player_tabs.setCurrentIndex(map_tab_index)
        QTimer.singleShot(150, extend_btn.click)

    _MAP_POLL_TICK_MS = 100

    def _register_map_polls(self, player_id, polls) -> None:
        """Start the one timer that polls the map page for clicks and button requests.

        ``polls`` is ((interval_ms, check), ...). The checks act on the *current* player's
        map, so one set is enough: the first registration owns the timer and later players'
        maps register nothing (they used to start nine idle timers each)."""
        if getattr(self, '_map_poll_timer', None) is not None:
            return
        from PyQt6.QtCore import QTimer
        schedule = [(max(1, int(ms) // self._MAP_POLL_TICK_MS), check) for ms, check in polls]
        state = {'tick': 0}

        def on_tick():
            state['tick'] += 1
            due = [check for every, check in schedule if state['tick'] % every == 0]
            if due:
                self._run_map_poll(due)

        timer = QTimer(self)
        timer.timeout.connect(on_tick)
        timer.start(self._MAP_POLL_TICK_MS)
        self._map_poll_timer = timer

    def _run_map_poll(self, checks) -> None:
        """Run due map polling callbacks, but only while the current player's map is on
        screen: every skipped poll is one less JavaScript round-trip interrupting rendering."""
        try:
            if self.operations is None or getattr(self, 'current_player_index', None) is None:
                return
            current = self.operations.get_current_player(self.current_player_index)
            if current is None:
                return
            if not self._is_map_tab_visible_for_player(self.operations.get_player_id(current)):
                return
        except Exception:
            return
        for check in checks:
            try:
                check()
            except Exception:
                logger.debug("map poll failed", exc_info=True)

    def _is_map_tab_visible_for_player(self, player_id) -> bool:
        """True when the player's Map subtab is the active, visible tab."""
        if not getattr(self, 'player_tabs_dict', None):
            return False
        player_tabs_dict = self.player_tabs_dict.get(player_id)
        if not isinstance(player_tabs_dict, dict):
            return False
        root = player_tabs_dict.get('player_root')
        if root is not None:
            # The player's own map is always on screen while their tab is shown.
            return getattr(self, 'tabs', None) is not None and self.tabs.currentWidget() is root
        player_tabs = player_tabs_dict.get('player_tabs')
        map_tab_index = player_tabs_dict.get('map_tab_index')
        if player_tabs is None or not isinstance(map_tab_index, int) or map_tab_index < 0:
            return False
        try:
            if not player_tabs.isTabVisible(map_tab_index):
                return False
            if player_tabs.currentIndex() != map_tab_index:
                return False
        except Exception:
            return False
        if hasattr(self, 'tabs') and self.tabs is not None:
            our_id = getattr(self, '_our_player_id', None)
            player_tab_widget = player_tabs_dict.get('player_tabs')
            if player_id == our_id and player_tab_widget is not None:
                for i in range(self.tabs.count()):
                    if self.tabs.widget(i) is player_tab_widget:
                        return self.tabs.currentIndex() == i
                return False
            other_container = getattr(self, '_other_players_container', None)
            if other_container is not None and player_tab_widget is not None:
                for i in range(self.tabs.count()):
                    if self.tabs.widget(i) is other_container:
                        if self.tabs.currentIndex() != i:
                            return False
                        break
        return True

    def _schedule_map_visible_js(self, web_view, delays=(0, 100, 400, 800)) -> None:
        """Ask Leaflet to re-measure the map container after the tab becomes visible."""
        if web_view is None:
            return
        for delay_ms in delays:
            def _run(wv=web_view):
                page = self._safe_get_webview_page(wv)
                if page and wv.parent() is not None:
                    page.runJavaScript(_MAP_ENSURE_VISIBLE_JS)
            QTimer.singleShot(delay_ms, _run)

    # A map page that has not finished loading after this long is treated as stuck (reloaded).
    MAP_LOAD_STUCK_SEC = 20.0

    def _map_load_in_flight(self, player_tabs_dict) -> bool:
        """True while this player's map page is loading (and has not been loading for too long)."""
        import time as _time
        started = player_tabs_dict.get('map_load_started_at') if isinstance(player_tabs_dict, dict) else None
        return started is not None and _time.monotonic() - started < self.MAP_LOAD_STUCK_SEC

    def _ensure_map_web_view_ready(self, player_id=None, force_invalidate: bool = True) -> None:
        """Ensure the OSM map web view exists, is visible, and Leaflet has valid dimensions."""
        if not getattr(self, 'operations', None) or not getattr(self, 'player_tabs_dict', None):
            return
        if player_id is None:
            player_id = getattr(self, 'current_player_index', None)
        if player_id is None:
            return
        player_tabs_dict = self.player_tabs_dict.get(player_id)
        if not isinstance(player_tabs_dict, dict) or player_tabs_dict.get('for_other_player'):
            return

        web_view_key = f'map_web_view_{player_id}'
        web_view = player_tabs_dict.get(web_view_key)
        page_ok = False
        parent_ok = False
        if web_view is not None:
            try:
                parent_ok = web_view.parent() is not None
            except Exception:
                parent_ok = False
            page_ok = self._safe_get_webview_page(web_view) is not None

        pending = player_tabs_dict.get('map_load_pending', False)
        loaded = player_tabs_dict.get('map_html_loaded', False)
        in_flight = web_view is not None and parent_ok and page_ok and self._map_load_in_flight(player_tabs_dict)
        needs_initial_load = (
            web_view is None or not (loaded or in_flight) or not parent_ok or not page_ok
        )
        if needs_initial_load or pending:
            if hasattr(self, 'DisplayMapInfo'):
                self.DisplayMapInfo(force_reload=False)
            web_view = player_tabs_dict.get(web_view_key)
            player_tabs_dict['map_load_pending'] = False

        map_container = player_tabs_dict.get('map_container')
        map_tab = player_tabs_dict.get('map_tab')
        if map_container is not None:
            map_container.setVisible(True)
            map_container.show()
        if map_tab is not None:
            map_tab.setVisible(True)

        if web_view is None:
            return

        web_view.setVisible(True)
        web_view.show()
        web_view.raise_()
        _install_map_web_view_resize_filter(web_view, map_container)

        if force_invalidate:
            self._schedule_map_visible_js(web_view)

    def DisplayMapInfo(self, force_reload: bool = False):
        import time

        t0 = time.perf_counter()
        refresh_kind = "skipped"
        preset_name = None
        logger.debug("Map refresh started (force_reload=%s)", force_reload)
        try:
            if not hasattr(self, 'player_tabs_dict'):
                return
            if not self.operations:
                return
            game_map = self.operations.get_map()
            if not game_map:
                return
            preset_name = getattr(game_map, 'map_preset_name', None)

            # Never reload map HTML while the player is placing line points — that wipes
            # isCreatingLine / clickedPoints and aborts in-progress creation.
            if self._any_map_edit_in_progress():
                try:
                    map_info_text = self._build_map_overview_text(game_map)
                    self._update_map_sidebars(map_info_text)
                    self._refresh_map_overlays()
                    refresh_kind = "overlay-during-line-edit"
                except Exception as e:
                    logger.debug("Lightweight DisplayMapInfo during line edit failed: %s", e)
                    refresh_kind = "overlay-during-line-edit-failed"
                return
            
            map_info_text = self._build_map_overview_text(game_map)
            if not self.player_tabs_dict:
                return
            
            first_key = next(iter(self.player_tabs_dict.keys()))
            first_value = self.player_tabs_dict[first_key]
            
            if isinstance(first_value, dict):
                self._update_map_sidebars(map_info_text)
                overlay_refresh_needed = False
                html_reload_players = 0
                for player_id, player_tabs_dict in self.player_tabs_dict.items():
                    map_layout = player_tabs_dict.get('map_layout')
                    map_container = player_tabs_dict.get('map_container')
                    
                    if map_layout is None:
                        continue

                    # Other players' tabs are read-only — skip expensive WebEngine map HTML.
                    if player_tabs_dict.get('for_other_player'):
                        continue
                    
                    # Get map tab and ensure it's visible
                    map_tab = player_tabs_dict.get('map_tab')
                    if map_tab is None:
                        continue
                    
                    # map_layout was already retrieved and validated above at line 4263
                    # If it was None, we would have already continued, so it's safe to use here
                    
                    # Check if web_view already exists - if so, reuse when valid (like qt.py)
                    existing_web_view = player_tabs_dict.get(f'map_web_view_{player_id}')
                    existing_refresh_btn = player_tabs_dict.get('refresh_map_btn')
                    
                    if existing_web_view:
                        try:
                            if existing_web_view.parent() is None:
                                existing_web_view = None
                            else:
                                page = self._safe_get_webview_page(existing_web_view)
                                if page is None:
                                    existing_web_view = None
                        except Exception:
                            existing_web_view = None

                    map_tab_visible = self._is_map_tab_visible_for_player(player_id)

                    # Defer WebEngine/Leaflet init until the Map tab is visible. Loading while
                    # hidden (e.g. game start on Assets tab) leaves a blank map that overlay
                    # refresh cannot fix.
                    if not map_tab_visible and not force_reload:
                        if not (existing_web_view and player_tabs_dict.get('map_html_loaded')):
                            player_tabs_dict['map_load_pending'] = True
                        if existing_web_view and player_tabs_dict.get('map_html_loaded'):
                            _install_map_web_view_resize_filter(existing_web_view, map_container)
                            overlay_refresh_needed = True
                        continue

                    player_tabs_dict['map_load_pending'] = False

                    # Reuse loaded map HTML — only refresh line overlays (avoids WebEngine OOM
                    # and preserves in-progress line creation / extension point placement).
                    if (
                        existing_web_view
                        and not force_reload
                        and (player_tabs_dict.get('map_html_loaded') or self._map_load_in_flight(player_tabs_dict))
                    ):
                        _install_map_web_view_resize_filter(existing_web_view, map_container)
                        if map_container is not None:
                            map_container.setVisible(True)
                        existing_web_view.setVisible(True)
                        existing_web_view.show()
                        self._schedule_map_visible_js(existing_web_view)
                        overlay_refresh_needed = True
                        continue

                    html_reload_players += 1
                    if not existing_web_view:
                        # Safely clear map_layout before creating new
                        try:
                            while map_layout.count():
                                child = map_layout.takeAt(0)
                                if child and child.widget():
                                    widget = child.widget()
                                    widget.setParent(None)
                                    widget.deleteLater()
                        except Exception as e:
                            logger.debug("Error clearing map_layout: %s", e)
                    
                    map_sidebar = player_tabs_dict.get('map_sidebar')
                    if map_sidebar:
                        map_sidebar.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
                        map_sidebar.setEnabled(True)
                        map_sidebar.setVisible(True)
                    
                    map_layout.setContentsMargins(5, 5, 5, 5)
                    map_layout.setSpacing(5)
                    
                    # Add refresh button when creating new (like qt.py)
                    if not existing_web_view:
                        refresh_btn = QPushButton("Refresh Map")
                        refresh_btn.clicked.connect(self._on_refresh_map_clicked)
                        refresh_btn.setMinimumHeight(30)
                        refresh_btn.setMinimumWidth(100)
                        map_layout.addWidget(refresh_btn, 0)
                        player_tabs_dict['refresh_map_btn'] = refresh_btn
                    else:
                        refresh_btn = existing_refresh_btn
                    
                    game_map = self.operations.get_map()
                    osm_map_created = existing_web_view is not None
                    
                    should_use_osm = hasattr(game_map, 'use_osm') and game_map.use_osm
                    
                    if should_use_osm and WEBENGINE_AVAILABLE and QWebEngineView is not None:
                        try:
                            app = QApplication.instance()
                            if app is None:
                                logger.error("QApplication instance not found!")
                                raise RuntimeError("QApplication instance required for QWebEngineView")
                            
                            if existing_web_view:
                                web_view = existing_web_view
                                logger.debug("Reusing existing web_view for player %s", player_id)
                            else:
                                logger.debug("Creating new web_view")
                                logger.debug("Creating QWebEngineView...")
                                web_view = new_map_web_view(map_container or map_tab)
                            settings = web_view.settings()
                            settings.setAttribute(
                                QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True
                            )
                            settings.setAttribute(
                                QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True
                            )
                            logger.debug("QWebEngineView created: %s", web_view)
                            
                            web_view.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
                            web_view.setMinimumSize(320, 200)
                            web_view.setMaximumSize(16777215, 16777215)
                            web_view.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
                            if not existing_web_view:
                                logger.debug("Adding web_view to map_layout...")
                                map_layout.addWidget(web_view, 1)
                            
                            player_tabs_dict[f'map_web_view_{player_id}'] = web_view
                            _install_map_web_view_resize_filter(web_view, map_container)
                            
                            # Sync load for both new and existing (like qt.py, but with _load_map_from_file for OSM tiles)
                            logger.debug("Generating HTML content...")
                            for _ in range(3):
                                QApplication.processEvents()
                            html_content = self._generate_osm_map_html(game_map)
                            for _ in range(3):
                                QApplication.processEvents()
                            
                            # Bind this player's objects now: the page finishes loading after
                            # this loop has moved on to other players.
                            def setup_after_load(success, web_view=web_view, player_id=player_id,
                                                 player_tabs_dict=player_tabs_dict):
                                player_tabs_dict['map_load_started_at'] = None
                                if success:
                                    try:
                                        player_tabs_dict['map_html_loaded'] = True
                                        player_tabs_dict['map_load_pending'] = False
                                        self._setup_map_event_handlers(web_view, player_id, player_tabs_dict)
                                        self._schedule_map_visible_js(web_view)
                                    except Exception as e:
                                        logger.debug("Error in setup_after_load: %s", e)
                                else:
                                    player_tabs_dict['map_html_loaded'] = False
                                    player_tabs_dict['map_load_pending'] = True
                            
                            try:
                                import time as _time
                                # Until it finishes, later refreshes reuse this load instead of
                                # starting the 1-2 MB page over (that aborted the first load).
                                player_tabs_dict['map_load_started_at'] = _time.monotonic()
                                _load_map_from_file(web_view, html_content, player_id, setup_after_load)
                            except Exception as e:
                                logger.error("Error loading map: %s", e)
                            
                            osm_map_created = True
                            logger.debug("SUCCESS: Map web view created for player %s", player_id)
                        except Exception as e:
                            import traceback
                            logger.error("ERROR creating QWebEngineView: %s", e)
                            logger.debug(traceback.format_exc())
                            # Fall back to canvas rendering
                            osm_map_created = False
                            logger.debug("Falling back to canvas rendering")
                    else:
                        logger.debug("Skipping OSM map creation (should_use_osm=%s, WEBENGINE_AVAILABLE=%s)", should_use_osm, WEBENGINE_AVAILABLE)
                        # Fallback: use QTextBrowser with static tiles when WebEngine unavailable
                        if should_use_osm:
                            try:
                                fallback_html = self._generate_simple_map_html_no_webengine(game_map)
                                fallback_browser = QTextBrowser(map_container or map_tab)
                                fallback_browser.setOpenExternalLinks(True)
                                fallback_browser.setHtml(fallback_html)
                                fallback_browser.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
                                fallback_browser.setMinimumSize(320, 200)
                                map_layout.addWidget(fallback_browser, 1)
                                osm_map_created = True
                                logger.debug("Using QTextBrowser fallback (static map, no interactivity)")
                            except Exception as e:
                                import traceback
                                logger.error("Fallback map failed: %s", e)
                                logger.debug(traceback.format_exc())
                    
                    if osm_map_created:
                        web_view = player_tabs_dict.get(f'map_web_view_{player_id}')
                        if web_view:
                            if hasattr(self, 'current_player_index') and self.current_player_index is not None:
                                try:
                                    first_player = self.operations.get_current_player(self.current_player_index)
                                    if first_player and player_id == self.operations.get_player_id(first_player):
                                        self.map_web_view = web_view
                                except Exception:
                                    pass
                    else:
                        # OSM map should have been created but wasn't - show error
                        error_label = QLabel("Error: Failed to load map. Please check console for details.")
                        error_label.setStyleSheet("color: red; font-weight: bold; padding: 20px;")
                        map_layout.addWidget(error_label)

                if overlay_refresh_needed:
                    self._refresh_map_overlays()
                    refresh_kind = "overlay"
                elif html_reload_players:
                    refresh_kind = f"full-reload({html_reload_players})"
                else:
                    refresh_kind = "sidebar-only"

        except Exception as e:
            import traceback
            refresh_kind = "error"
            logger.error("ERROR in DisplayMapInfo: %s", e)
            logger.debug(traceback.format_exc())
        finally:
            logger.debug(
                "Map refresh finished (%s, force_reload=%s, preset=%s) in %.3fs",
                refresh_kind,
                force_reload,
                preset_name or DEFAULT_PRESET_NAME,
                time.perf_counter() - t0,
            )
    
    def _connect_map_sidebar_buttons(self, player_id, player_tabs_dict):
        if player_tabs_dict.get('for_other_player'):
            # Read-only map view: disable all sidebar buttons
            for key in ('create_line_btn', 'finish_line_btn', 'cancel_line_btn', 'extend_line_btn',
                        'finish_extend_btn', 'cancel_extend_btn', 'line_name_input', 'extend_line_combo',
                        'duplicate_line_combo', 'duplicate_line_btn', 'duplicate_segment_btn', 'cancel_duplicate_btn',
                        'sell_segment_btn', 'sell_segment_combo', 'cancel_sell_segment_btn',
                        'sell_line_btn', 'sell_line_combo',
                        'station_name_input', 'station_line_combo'):
                w = player_tabs_dict.get(key)
                if w is not None:
                    w.setEnabled(False)
            map_sidebar = player_tabs_dict.get('map_sidebar')
            if map_sidebar:
                for child in map_sidebar.findChildren(QPushButton):
                    child.setEnabled(False)
            return
        create_line_btn = player_tabs_dict.get('create_line_btn')
        finish_line_btn = player_tabs_dict.get('finish_line_btn')
        cancel_line_btn = player_tabs_dict.get('cancel_line_btn')
        
        if create_line_btn:
            receivers = create_line_btn.receivers(create_line_btn.clicked)
            if receivers > 0:
                create_line_btn.clicked.disconnect()
            
            def start_line_creation():
                # Use the player_id for this specific button, not current_player_index
                # This ensures each player's button works correctly
                current_player_tabs_dict = self.player_tabs_dict.get(player_id)
                if not current_player_tabs_dict:
                    QMessageBox.warning(self, "Error", "Player tabs not found.")
                    return
                
                # Get the player object for this player_id
                players = self.operations.get_players()
                current_player = None
                for p in players:
                    if self.operations.get_player_id(p) == player_id:
                        current_player = p
                        break
                
                if not current_player:
                    QMessageBox.warning(self, "Error", "No active player.")
                    return
                
                line_name_widget = current_player_tabs_dict.get('line_name_input')
                if not line_name_widget:
                    QMessageBox.warning(self, "Error", "Line name input not found.")
                    return
                
                from PyQt6.QtWidgets import QLineEdit
                if not isinstance(line_name_widget, QLineEdit):
                    QMessageBox.warning(self, "Error", "Line name input is not a valid widget.")
                    return
                
                line_name = line_name_widget.text()
                if line_name is None:
                    line_name = ""
                line_name = line_name.strip()
                
                if not line_name:
                    QMessageBox.warning(self, "Error", "Please enter a line name first.")
                    return
                
                web_view = current_player_tabs_dict.get(f'map_web_view_{player_id}')
                if not web_view:
                    web_view = self.map_web_view
                
                page = self._safe_get_webview_page(web_view)
                if page:
                    page.runJavaScript("window.startLineCreation();")
                    self._set_map_snap_to_streets(player_id, None)   # (the map page may have reloaded)
                    self._set_line_creation_active(current_player_tabs_dict, True)
                    logger.debug("Started line creation for player %s: %s", player_id, line_name)
                else:
                    QMessageBox.warning(self, "Error", "Map is not ready. Please wait for map to load.")
                    return
                
                if create_line_btn:
                    create_line_btn.setEnabled(False)
                if finish_line_btn:
                    finish_line_btn.setEnabled(True)
                if cancel_line_btn:
                    cancel_line_btn.setEnabled(True)
            
            create_line_btn.clicked.connect(start_line_creation)
        
        if cancel_line_btn:
            receivers = cancel_line_btn.receivers(cancel_line_btn.clicked)
            if receivers > 0:
                cancel_line_btn.clicked.disconnect()
            
            def cancel_line_creation():
                # Use the player_id for this specific button
                current_player_tabs_dict = self.player_tabs_dict.get(player_id)
                if not current_player_tabs_dict:
                    return
                
                web_view = current_player_tabs_dict.get(f'map_web_view_{player_id}')
                if not web_view:
                    web_view = self.map_web_view
                
                page = self._safe_get_webview_page(web_view)
                if page:
                    page.runJavaScript("window.cancelLineCreation();")
                self._set_line_creation_active(current_player_tabs_dict, False)
                
                line_points_label = current_player_tabs_dict.get('line_points_label')
                if create_line_btn:
                    create_line_btn.setEnabled(True)
                if finish_line_btn:
                    finish_line_btn.setEnabled(False)
                if cancel_line_btn:
                    cancel_line_btn.setEnabled(False)
                if line_points_label:
                    line_points_label.setText("Points: 0")
            
            cancel_line_btn.clicked.connect(cancel_line_creation)
        
        if finish_line_btn:
            receivers = finish_line_btn.receivers(finish_line_btn.clicked)
            if receivers > 0:
                finish_line_btn.clicked.disconnect()
            
            def finish_line_creation():
                # Use the player_id for this specific button
                current_player_tabs_dict = self.player_tabs_dict.get(player_id)
                if not current_player_tabs_dict:
                    QMessageBox.warning(self, "Error", "Player tabs not found.")
                    return
                
                # Get the player object for this player_id
                players = self.operations.get_players()
                current_player = None
                for p in players:
                    if self.operations.get_player_id(p) == player_id:
                        current_player = p
                        break
                
                if not current_player:
                    QMessageBox.warning(self, "Error", "No active player.")
                    return
                
                line_name_widget = current_player_tabs_dict.get('line_name_input')
                line_name = ""
                if line_name_widget:
                    line_name = line_name_widget.text().strip()
                
                if not line_name:
                    QMessageBox.warning(self, "Error", "Please enter a line name first.")
                    return
                
                current_web_view = current_player_tabs_dict.get(f'map_web_view_{player_id}')
                if not current_web_view:
                    current_web_view = self.map_web_view
                
                page = self._safe_get_webview_page(current_web_view)
                if not page:
                    QMessageBox.warning(self, "Error", "Map is not ready.")
                    return

                if current_player_tabs_dict.get('line_creation_finishing'):
                    return
                current_player_tabs_dict['line_creation_finishing'] = True

                def process_line_points(points_json):
                    """Run on the Qt main loop — never open modal dialogs from a WebEngine JS callback."""

                    def _reenable_finish():
                        current_player_tabs_dict['line_creation_finishing'] = False
                        fl_btn = current_player_tabs_dict.get('finish_line_btn')
                        if fl_btn:
                            fl_btn.setEnabled(True)

                    try:
                        latlon_points = parse_map_latlon_points_json(points_json)
                        if latlon_points is None:
                            QMessageBox.warning(self, "Error", "A line needs at least 2 points.")
                            _reenable_finish()
                            return

                        try:
                            latlon_points, snap_flags = self.operations.split_snap_flags(latlon_points)
                            grid_points = self.operations.convert_latlon_points_to_grid(latlon_points)
                            # Points clicked with Snap to streets on go to the nearest street (and
                            # the route follows the streets between two of them).
                            grid_points = self.operations.snap_route_points_to_streets(grid_points, snap_flags)
                        except Exception as e:
                            QMessageBox.warning(self, "Error", str(e))
                            _reenable_finish()
                            return
                        if not grid_points or len(grid_points) < 2:
                            QMessageBox.warning(self, "Error", "Failed to convert coordinates.")
                            _reenable_finish()
                            return

                        line_type_dlg = QDialog(self)
                        line_type_dlg.setWindowTitle("Select Line Type")
                        line_type_dlg.setGeometry(300, 300, 300, 150)
                        line_type_layout = QVBoxLayout()
                        line_type_layout.addWidget(QLabel("What type of line do you want to create?"))
                        line_type_combo = QComboBox()
                        line_type_combo.addItems(['Train Line', 'Ferry Line', 'Bus Line'])
                        line_type_layout.addWidget(line_type_combo)
                        line_type_btn_layout = QHBoxLayout()
                        line_type_ok_btn = QPushButton("OK")
                        line_type_cancel_btn = QPushButton("Cancel")
                        line_type_ok_btn.clicked.connect(line_type_dlg.accept)
                        line_type_cancel_btn.clicked.connect(line_type_dlg.reject)
                        line_type_btn_layout.addWidget(line_type_ok_btn)
                        line_type_btn_layout.addWidget(line_type_cancel_btn)
                        line_type_layout.addLayout(line_type_btn_layout)
                        line_type_dlg.setLayout(line_type_layout)

                        if line_type_dlg.exec() != QDialog.DialogCode.Accepted:
                            _reenable_finish()
                            return

                        selected_type = line_type_combo.currentText()
                        is_ferry_line = (selected_type == 'Ferry Line')
                        is_bus_line = (selected_type == 'Bus Line')
                        # (Commuter rail is a train line: one that runs straight between towns
                        # instead of along streets is accepted when it meets the commuter rules.)
                        commuter_rail = False

                        def handle_line_creation_result(res=None, err_occurred=False, err_msg=""):
                            if err_occurred:
                                QMessageBox.warning(self, "Error", f"Failed to create line: {err_msg}")
                                _reenable_finish()
                                return
                            if not res:
                                QMessageBox.warning(self, "Error", "Failed to create line.")
                                _reenable_finish()
                                return

                            if res.get('success') is False:
                                error_message = res.get('error_message', 'Unknown error')
                                if is_ferry_line:
                                    QMessageBox.warning(self, "Cannot Create Ferry Line", error_message)
                                elif is_bus_line:
                                    QMessageBox.warning(self, "Cannot Create Bus Line", error_message)
                                else:
                                    QMessageBox.warning(self, "Cannot Create Line", error_message)
                                _reenable_finish()
                                return

                            if is_ferry_line:
                                line_type_str = "Ferry line"
                            elif is_bus_line:
                                line_type_str = "Bus line"
                            else:
                                line_type_str = "Line"

                            self.add_message(f"Line '{line_name}' construction started.")
                            seg_queued = res.get('segments_queued')
                            seg_note = (
                                f"\n{seg_queued} segment(s) added to the construction queue."
                                if seg_queued else ""
                            )
                            nimby = res.get('nimby_lawsuit')
                            if nimby:
                                if nimby.get('agency_won'):
                                    self.add_message(
                                        f"NIMBYs sued {current_player.get_name()} over the new line "
                                        f"({nimby.get('excuse', 'complaint')}) — penalty ${fmt_money(nimby.get('penalty', 0))}."
                                    )
                                else:
                                    self.add_message(
                                        f"NIMBYs challenged {current_player.get_name()} over the new line "
                                        f"({nimby.get('excuse', 'complaint')}) — your lawyers won."
                                    )
                            QMessageBox.information(
                                self, f"{line_type_str} Created",
                                f"Line '{line_name}' is being built. Estimated completion: "
                                f"{res['build_time']} turns.{seg_note}",
                            )

                            finish_web_view = current_player_tabs_dict.get(f'map_web_view_{player_id}')
                            if not finish_web_view:
                                finish_web_view = self.map_web_view
                            finish_page = self._safe_get_webview_page(finish_web_view)
                            if finish_page:
                                finish_page.runJavaScript("window.cancelLineCreation();")
                            self._set_line_creation_active(current_player_tabs_dict, False)

                            create_btn = current_player_tabs_dict.get('create_line_btn')
                            finish_btn = current_player_tabs_dict.get('finish_line_btn')
                            cancel_btn = current_player_tabs_dict.get('cancel_line_btn')
                            line_points_label = current_player_tabs_dict.get('line_points_label')
                            if create_btn:
                                create_btn.setEnabled(True)
                            if finish_btn:
                                finish_btn.setEnabled(False)
                            if cancel_btn:
                                cancel_btn.setEnabled(False)
                            if line_name_widget:
                                line_name_widget.clear()
                            if line_points_label:
                                line_points_label.setText("Points: 0")

                            QTimer.singleShot(300, self._refresh_after_human_line_build)

                        def start_line_creation_worker():
                            fl_btn = current_player_tabs_dict.get('finish_line_btn')
                            if fl_btn:
                                fl_btn.setEnabled(False)
                            try:
                                res = self._human_create_line_with_elevation_prompt(
                                    line_name, grid_points, current_player,
                                    is_ferry_line=is_ferry_line, is_bus_line=is_bus_line,
                                    commuter_rail=commuter_rail,
                                )
                                if res is None:
                                    _reenable_finish()
                                    return
                                handle_line_creation_result(res, False, "")
                            except Exception as e:
                                import traceback
                                logger.error("Error in line creation: %s", e)
                                traceback.print_exc()
                                handle_line_creation_result(None, True, str(e))

                        QTimer.singleShot(0, start_line_creation_worker)
                    except Exception as e:
                        import traceback
                        logger.error("Error processing line points: %s", e)
                        traceback.print_exc()
                        QMessageBox.warning(self, "Error", f"Failed to create line: {e}")
                        _reenable_finish()

                def handle_points(points_json):
                    # Defer out of the WebEngine JS callback — modal dialogs there abort Qt.
                    QTimer.singleShot(0, lambda pj=points_json: process_line_points(pj))

                page.runJavaScript(MAP_JS_FINISH_LINE_CREATION, handle_points)
            
            finish_line_btn.clicked.connect(finish_line_creation)
        
        extend_line_btn = player_tabs_dict.get('extend_line_btn')
        if extend_line_btn:
            receivers = extend_line_btn.receivers(extend_line_btn.clicked)
            if receivers > 0:
                extend_line_btn.clicked.disconnect()
            
            def start_extend_line():
                current_player = self.operations.get_current_player(self.current_player_index)
                if not current_player:
                    QMessageBox.warning(self, "Error", "No active player.")
                    return
                
                current_player_id = self.operations.get_player_id(current_player)
                current_player_tabs_dict = self.player_tabs_dict.get(current_player_id)
                if not current_player_tabs_dict:
                    QMessageBox.warning(self, "Error", "Player tabs not found.")
                    return
                
                extend_line_combo = current_player_tabs_dict.get('extend_line_combo')
                if not extend_line_combo:
                    QMessageBox.warning(self, "Error", "Extend line combo not found.")
                    return
                
                selected_line = extend_line_combo.currentText()
                if not selected_line or selected_line == "Select line...":
                    QMessageBox.warning(self, "Error", "Please select a line to extend first.")
                    return
                
                web_view = current_player_tabs_dict.get(f'map_web_view_{current_player_id}')
                if not web_view:
                    web_view = self.map_web_view
                
                page = self._safe_get_webview_page(web_view)
                if page:
                    import json
                    game_map = self.operations.get_map()
                    attach_start, attach_end = self._extension_attach_latlon_endpoints(selected_line, game_map)
                    js_code = (
                        f"window.startLineExtension({json.dumps(selected_line)}, "
                        f"{json.dumps(attach_start)}, {json.dumps(attach_end)});"
                    )
                    page.runJavaScript(js_code)
                    self._set_map_snap_to_streets(current_player_id, None)   # (the map page may have reloaded)
                    self._set_line_extension_active(current_player_tabs_dict, True)
                    
                    finish_extend_btn = current_player_tabs_dict.get('finish_extend_btn')
                    cancel_extend_btn = current_player_tabs_dict.get('cancel_extend_btn')
                    extend_line_btn = current_player_tabs_dict.get('extend_line_btn')
                    
                    if extend_line_btn:
                        extend_line_btn.setEnabled(False)
                    if finish_extend_btn:
                        finish_extend_btn.setEnabled(True)
                    if cancel_extend_btn:
                        cancel_extend_btn.setEnabled(True)
                    extend_line_points_label = current_player_tabs_dict.get('extend_line_points_label')
                    if extend_line_points_label:
                        extend_line_points_label.setText(
                            "Click 1: nearest line end → point. Click 2+: prior point → next."
                        )
                else:
                    QMessageBox.warning(self, "Error", "Map is not ready.")
            
            extend_line_btn.clicked.connect(start_extend_line)
            
            finish_extend_btn = player_tabs_dict.get('finish_extend_btn')
            cancel_extend_btn = player_tabs_dict.get('cancel_extend_btn')
            
            if finish_extend_btn:
                receivers = finish_extend_btn.receivers(finish_extend_btn.clicked)
                if receivers > 0:
                    finish_extend_btn.clicked.disconnect()
                
                def finish_extend_line():
                    current_player = self.operations.get_current_player(self.current_player_index)
                    if not current_player:
                        QMessageBox.warning(self, "Error", "No active player.")
                        return
                    
                    current_player_id = self.operations.get_player_id(current_player)
                    current_player_tabs_dict = self.player_tabs_dict.get(current_player_id)
                    if not current_player_tabs_dict:
                        QMessageBox.warning(self, "Error", "Player tabs not found.")
                        return
                    
                    extend_line_combo = current_player_tabs_dict.get('extend_line_combo')
                    if not extend_line_combo:
                        return
                    
                    selected_line = extend_line_combo.currentText()
                    if not selected_line or selected_line == "Select line...":
                        QMessageBox.warning(self, "Error", "Please select a line to extend.")
                        return
                    
                    current_web_view = current_player_tabs_dict.get(f'map_web_view_{current_player_id}')
                    if not current_web_view:
                        current_web_view = self.map_web_view
                    
                    page = self._safe_get_webview_page(current_web_view)
                    if not page:
                        QMessageBox.warning(self, "Error", "Map is not ready.")
                        return

                    if current_player_tabs_dict.get('line_extension_finishing'):
                        return
                    current_player_tabs_dict['line_extension_finishing'] = True
                    feb = current_player_tabs_dict.get('finish_extend_btn')
                    if feb:
                        feb.setEnabled(False)

                    def process_extend_points(points_json):
                        import json

                        def _reenable_finish_extend():
                            current_player_tabs_dict['line_extension_finishing'] = False
                            feb2 = current_player_tabs_dict.get('finish_extend_btn')
                            if feb2:
                                feb2.setEnabled(True)

                        def _finish_extension_ui(result):
                            if not result:
                                QMessageBox.warning(self, "Error", "Failed to extend line.")
                                _reenable_finish_extend()
                                return
                            if result.get('success') is False:
                                QMessageBox.warning(
                                    self, "Cannot Extend Line",
                                    result.get('error_message', 'Unknown error'),
                                )
                                _reenable_finish_extend()
                                return

                            self.add_message(f"Line '{selected_line}' extension started.")

                            finish_web_view = current_player_tabs_dict.get(f'map_web_view_{current_player_id}')
                            if not finish_web_view:
                                finish_web_view = self.map_web_view
                            finish_page = self._safe_get_webview_page(finish_web_view)
                            if finish_page:
                                finish_page.runJavaScript("window.cancelLineExtension();")
                            self._set_line_extension_active(current_player_tabs_dict, False)

                            elb = current_player_tabs_dict.get('extend_line_btn')
                            feb3 = current_player_tabs_dict.get('finish_extend_btn')
                            ceb = current_player_tabs_dict.get('cancel_extend_btn')
                            epl = current_player_tabs_dict.get('extend_line_points_label')
                            if elb:
                                elb.setEnabled(True)
                            if feb3:
                                feb3.setEnabled(False)
                            if ceb:
                                ceb.setEnabled(False)
                            if epl:
                                epl.setText("Points: 0")

                            # The dashed extension and its construction job appear at once,
                            # before the confirmation box.
                            self._refresh_after_human_line_build()
                            QMessageBox.information(
                                self, "Line Extended",
                                f"Line '{selected_line}' extension is being built. "
                                f"Estimated completion: {result['build_time']} turns.",
                            )

                        try:
                            if not points_json:
                                QMessageBox.warning(self, "Error", "No points received from map.")
                                _reenable_finish_extend()
                                return

                            latlon_points = json.loads(points_json) if isinstance(points_json, str) else points_json
                            extend_from_end = None
                            if isinstance(latlon_points, dict):
                                extend_from_end = latlon_points.get('extendFromEnd')
                                latlon_points = latlon_points.get('points') or []
                            if not latlon_points or len(latlon_points) < 1:
                                QMessageBox.warning(self, "Error", "At least one point is required to extend a line.")
                                _reenable_finish_extend()
                                return

                            try:
                                latlon_points, snap_flags = self.operations.split_snap_flags(latlon_points)
                                grid_points = self.operations.convert_latlon_points_to_grid(latlon_points)
                            except Exception as e:
                                QMessageBox.warning(self, "Error", str(e))
                                _reenable_finish_extend()
                                return
                            if not grid_points or len(grid_points) < 1:
                                QMessageBox.warning(self, "Error", "Failed to convert coordinates.")
                                _reenable_finish_extend()
                                return
                            # The game decides which end the extension starts from (nearest end of
                            # the whole planned line to the first click), not the map page: the
                            # page's copy of the line's ends can be stale (it was the cause of
                            # extensions starting from the far end in network games).
                            map_choice = extend_from_end
                            extend_from_end = self.operations.extension_attach_from_closest_end(
                                selected_line, grid_points[0],
                            )
                            if any(snap_flags):
                                # Snap to streets: from the line end the extension joins.
                                ends = self.operations.get_extension_attach_endpoints(selected_line)
                                anchor = ends[1] if extend_from_end else ends[0]
                                grid_points = self.operations.snap_route_points_to_streets(
                                    grid_points, snap_flags, anchor=anchor, extending=selected_line)
                            if map_choice is not None and bool(map_choice) != bool(extend_from_end):
                                logger.info("Extension of %s: map chose the %s end, game chose the %s end",
                                            selected_line, 'end' if map_choice else 'start',
                                            'end' if extend_from_end else 'start')

                            is_ferry_line, is_bus_line = self.operations.get_line_build_type_flags(selected_line)

                            num_segments = max(1, len(grid_points))
                            extension_timeout_timer = None
                            epl = current_player_tabs_dict.get('extend_line_points_label')
                            if epl:
                                epl.setText("Processing extension…")

                            def _clear_extension_timeout():
                                nonlocal extension_timeout_timer
                                if extension_timeout_timer is not None:
                                    extension_timeout_timer.stop()
                                    extension_timeout_timer = None

                            def start_extend_worker():
                                app = QApplication.instance()
                                if app:
                                    app.processEvents()
                                try:
                                    ext_result = self._human_extend_line_with_elevation_prompt(
                                        selected_line, current_player, grid_points, extend_from_end,
                                        is_ferry_line=is_ferry_line, is_bus_line=is_bus_line,
                                    )
                                    _clear_extension_timeout()
                                    if app:
                                        app.processEvents()
                                    if ext_result is None:
                                        _reenable_finish_extend()
                                        return
                                    _finish_extension_ui(ext_result)
                                except Exception as e:
                                    _clear_extension_timeout()
                                    QMessageBox.warning(self, "Error", str(e))
                                    _reenable_finish_extend()

                            def _on_extension_timeout():
                                nonlocal extension_timeout_timer
                                extension_timeout_timer = None
                                QMessageBox.information(
                                    self, "Still Working",
                                    "Line extension is taking longer than expected "
                                    f"(max {num_segments * 5} seconds). You can continue using the app; "
                                    "you'll be notified when it finishes.",
                                )

                            extension_timeout_timer = QTimer(self)
                            extension_timeout_timer.setSingleShot(True)
                            extension_timeout_timer.timeout.connect(_on_extension_timeout)
                            extension_timeout_timer.start(
                                LINE_EXTENSION_MAX_MS_PER_SEGMENT * num_segments,
                            )
                            QTimer.singleShot(0, start_extend_worker)
                        except Exception as e:
                            import traceback
                            logger.error("Error processing extend points: %s", e)
                            traceback.print_exc()
                            QMessageBox.warning(self, "Error", f"Failed to extend line: {e}")
                            _reenable_finish_extend()

                    def handle_extend_points(points_json):
                        QTimer.singleShot(0, lambda pj=points_json: process_extend_points(pj))

                    page.runJavaScript("JSON.stringify(window.finishLineExtension());", handle_extend_points)
                
                finish_extend_btn.clicked.connect(finish_extend_line)
            
            if cancel_extend_btn:
                receivers = cancel_extend_btn.receivers(cancel_extend_btn.clicked)
                if receivers > 0:
                    cancel_extend_btn.clicked.disconnect()
                
                def cancel_extend_line():
                    current_player = self.operations.get_current_player(self.current_player_index)
                    if not current_player:
                        return
                    
                    current_player_id = self.operations.get_player_id(current_player)
                    current_player_tabs_dict = self.player_tabs_dict.get(current_player_id)
                    if not current_player_tabs_dict:
                        return
                    
                    web_view = current_player_tabs_dict.get(f'map_web_view_{current_player_id}')
                    if not web_view:
                        web_view = self.map_web_view
                    
                    page = self._safe_get_webview_page(web_view)
                    if page:
                        page.runJavaScript("window.cancelLineExtension();")
                    self._set_line_extension_active(current_player_tabs_dict, False)
                    current_player_tabs_dict['line_extension_finishing'] = False
                    
                    extend_line_btn = current_player_tabs_dict.get('extend_line_btn')
                    finish_extend_btn = current_player_tabs_dict.get('finish_extend_btn')
                    cancel_extend_btn = current_player_tabs_dict.get('cancel_extend_btn')
                    extend_line_points_label = current_player_tabs_dict.get('extend_line_points_label')
                    
                    if extend_line_btn:
                        extend_line_btn.setEnabled(True)
                    if finish_extend_btn:
                        finish_extend_btn.setEnabled(False)
                    if cancel_extend_btn:
                        cancel_extend_btn.setEnabled(False)
                    if extend_line_points_label:
                        extend_line_points_label.setText("Points: 0")
                
                cancel_extend_btn.clicked.connect(cancel_extend_line)

        for key, action in (
            ('duplicate_line_btn', self._show_duplicate_line_dialog),
            ('duplicate_segment_btn', lambda name: self._start_duplicate_segment(player_id, name)),
        ):
            button = player_tabs_dict.get(key)
            if button is None:
                continue
            if button.receivers(button.clicked) > 0:
                button.clicked.disconnect()

            def chosen_line(_checked=False, action=action):
                combo = (self.player_tabs_dict.get(player_id) or {}).get('duplicate_line_combo')
                name = combo.currentText() if combo is not None else ''
                if not name or name == "Select line...":
                    QMessageBox.warning(self, "Duplicate Line", "Please select a line first.")
                    return
                action(name)

            button.clicked.connect(chosen_line)
        cancel_duplicate_btn = player_tabs_dict.get('cancel_duplicate_btn')
        if cancel_duplicate_btn is not None:
            if cancel_duplicate_btn.receivers(cancel_duplicate_btn.clicked) > 0:
                cancel_duplicate_btn.clicked.disconnect()
            cancel_duplicate_btn.clicked.connect(lambda: self._end_duplicate_segment(player_id))

        sell_segment_btn = player_tabs_dict.get('sell_segment_btn')
        cancel_sell_segment_btn = player_tabs_dict.get('cancel_sell_segment_btn')
        if sell_segment_btn:
            receivers = sell_segment_btn.receivers(sell_segment_btn.clicked)
            if receivers > 0:
                sell_segment_btn.clicked.disconnect()

            def start_sell_segment():
                current_player_tabs_dict = self.player_tabs_dict.get(player_id)
                if not current_player_tabs_dict:
                    QMessageBox.warning(self, "Error", "Player tabs not found.")
                    return
                sell_segment_combo = current_player_tabs_dict.get('sell_segment_combo')
                if not sell_segment_combo:
                    QMessageBox.warning(self, "Error", "Line selector not found.")
                    return
                selected_line = sell_segment_combo.currentText()
                if not selected_line or selected_line == "Select line...":
                    QMessageBox.warning(self, "Error", "Please select a line first.")
                    return
                line = self.operations.get_map_lines().get(selected_line)
                if line is None:
                    QMessageBox.warning(self, "Error", f"Line '{selected_line}' is not built yet.")
                    return
                web_view = current_player_tabs_dict.get(f'map_web_view_{player_id}')
                if not web_view:
                    web_view = self.map_web_view
                page = self._safe_get_webview_page(web_view)
                if not page:
                    QMessageBox.warning(self, "Error", "Map is not ready.")
                    return
                import json
                if current_player_tabs_dict.get('duplicate_segment_active'):
                    self._end_duplicate_segment(player_id)
                page.runJavaScript(f"window.startLineSegmentSell({json.dumps(selected_line)});")
                self._set_line_segment_sell_active(current_player_tabs_dict, True)
                sell_segment_btn.setEnabled(False)
                if cancel_sell_segment_btn:
                    cancel_sell_segment_btn.setEnabled(True)
                sell_segment_points_label = current_player_tabs_dict.get('sell_segment_points_label')
                if sell_segment_points_label:
                    sell_segment_points_label.setText("Click 2 points on the selected line.")

            sell_segment_btn.clicked.connect(start_sell_segment)

        if cancel_sell_segment_btn:
            receivers = cancel_sell_segment_btn.receivers(cancel_sell_segment_btn.clicked)
            if receivers > 0:
                cancel_sell_segment_btn.clicked.disconnect()

            def cancel_sell_segment():
                current_player_tabs_dict = self.player_tabs_dict.get(player_id)
                if not current_player_tabs_dict:
                    return
                web_view = current_player_tabs_dict.get(f'map_web_view_{player_id}')
                if not web_view:
                    web_view = self.map_web_view
                page = self._safe_get_webview_page(web_view)
                if page:
                    page.runJavaScript("window.cancelLineSegmentSell();")
                self._set_line_segment_sell_active(current_player_tabs_dict, False)
                current_player_tabs_dict['line_segment_sell_finishing'] = False
                ssb = current_player_tabs_dict.get('sell_segment_btn')
                csb = current_player_tabs_dict.get('cancel_sell_segment_btn')
                spl = current_player_tabs_dict.get('sell_segment_points_label')
                if ssb:
                    ssb.setEnabled(True)
                if csb:
                    csb.setEnabled(False)
                if spl:
                    spl.setText("Clicks: 0/2")

            cancel_sell_segment_btn.clicked.connect(cancel_sell_segment)

        sell_line_btn = player_tabs_dict.get('sell_line_btn')
        if sell_line_btn:
            receivers = sell_line_btn.receivers(sell_line_btn.clicked)
            if receivers > 0:
                sell_line_btn.clicked.disconnect()

            def sell_entire_line():
                current_player_tabs_dict = self.player_tabs_dict.get(player_id)
                if not current_player_tabs_dict:
                    QMessageBox.warning(self, "Error", "Player tabs not found.")
                    return
                sell_line_combo = current_player_tabs_dict.get('sell_line_combo')
                if not sell_line_combo:
                    QMessageBox.warning(self, "Error", "Line selector not found.")
                    return
                selected_line = sell_line_combo.currentText()
                if not selected_line or selected_line == "Select line...":
                    QMessageBox.warning(self, "Error", "Please select a line first.")
                    return
                line = self.operations.get_map_lines().get(selected_line)
                if line is None:
                    QMessageBox.warning(self, "Error", f"Line '{selected_line}' is not built yet.")
                    return
                current_player = self.operations.get_current_player(self.current_player_index)
                if not current_player:
                    return
                if selected_line not in current_player.get_line_names():
                    QMessageBox.warning(self, "Cannot Sell Line", "You can only sell lines you own.")
                    return
                refund = self.operations.estimate_line_scrap_refund(selected_line)
                reply = QMessageBox.question(
                    self,
                    "Confirm Sell Line",
                    f"Scrap entire line '{selected_line}'?\n\n"
                    f"Estimated refund: ${fmt_money(refund)}\n"
                    f"Trainsets will be unassigned and single-line stations removed.",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                if reply != QMessageBox.StandardButton.Yes:
                    return
                try:
                    result = self.operations.submit_move(current_player, 'sell_line', line_name=selected_line)
                    closed = result.get('closed_stations') or []
                    msg = f"Line '{selected_line}' sold for ${fmt_money(result.get('refund', 0))}."
                    if closed:
                        msg += f"\nClosed stations: {', '.join(closed)}"
                    QMessageBox.information(self, "Line Sold", msg)
                    self._refresh_after_human_line_build()
                    self._refresh_assets_now('DisplayLinesControls', current_player)
                except Exception as e:
                    QMessageBox.warning(self, "Error", f"Failed to sell line: {str(e)}")

            sell_line_btn.clicked.connect(sell_entire_line)
        
        create_station_btn = player_tabs_dict.get('create_station_btn')
        station_name_input = player_tabs_dict.get('station_name_input')
        station_line_combo = player_tabs_dict.get('station_line_combo')
        
        if create_station_btn and station_name_input and station_line_combo:
            receivers = create_station_btn.receivers(create_station_btn.clicked)
            if receivers > 0:
                create_station_btn.clicked.disconnect()
            
            def start_station_creation():
                # Use the player_id for this specific button, not current_player_index
                current_player_tabs_dict = self.player_tabs_dict.get(player_id)
                if not current_player_tabs_dict:
                    QMessageBox.warning(self, "Error", "Player tabs not found.")
                    return
                
                # Get the player object for this player_id
                players = self.operations.get_players()
                current_player = None
                for p in players:
                    if self.operations.get_player_id(p) == player_id:
                        current_player = p
                        break
                
                if not current_player:
                    QMessageBox.warning(self, "Error", "No active player.")
                    return
                
                # Get widgets from the current player's tabs dict
                station_name_input_widget = current_player_tabs_dict.get('station_name_input')
                station_line_combo_widget = current_player_tabs_dict.get('station_line_combo')
                
                station_name = station_name_input_widget.text().strip() if station_name_input_widget else ""
                selected_line = station_line_combo_widget.currentText() if station_line_combo_widget else ""
                
                if not station_name:
                    QMessageBox.warning(self, "Error", "Please enter a station name.")
                    return
                
                if not selected_line or selected_line == "Select line...":
                    QMessageBox.warning(self, "Error", "Please select a line.")
                    return
                
                # Store station creation state in Python (synchronous)
                if not hasattr(self, '_station_creation_state'):
                    self._station_creation_state = {}
                self._station_creation_state[player_id] = {
                    'active': True,
                    'line_name': selected_line,
                    'station_name': station_name
                }
                
                web_view = current_player_tabs_dict.get(f'map_web_view_{player_id}')
                if not web_view:
                    web_view = getattr(self, 'map_web_view', None)
                
                # Safety check to prevent segfault
                page = self._safe_get_webview_page(web_view)
                if page:
                    try:
                        # Escape the line name for JavaScript
                        escaped_line = selected_line.replace("'", "\\'").replace('"', '\\"')
                        js_code = f"window.startStationCreationWithLine('{escaped_line}');"
                        page.runJavaScript(js_code)
                        # Non-blocking hint: the next step is a click on the map, so a modal
                        # box here only adds a dialog to dismiss first.
                        hint = f"Click on a point on line '{selected_line}' to place station '{station_name}'."
                        self.add_message(hint)
                        if self.statusBar() is not None:
                            self.statusBar().showMessage(hint, 15000)
                    except Exception as e:
                        QMessageBox.warning(self, "Error", f"Failed to start station creation: {str(e)}")
                else:
                    QMessageBox.warning(self, "Error", "Map is not ready. Please wait for the map to load.")
                    return
            
            create_station_btn.clicked.connect(start_station_creation)
    
    def _safe_get_webview_page(self, web_view):
        """Safely get the page from a web_view, returning None if not available.
        Prevents segfaults from accessing deleted or invalid pages."""
        if not web_view:
            return None
        try:
            page = web_view.page()
            if page is None:
                return None
            # Additional check: try to access a safe property to ensure page is valid
            _ = page.url()  # This will raise RuntimeError if page is deleted
            return page
        except (RuntimeError, AttributeError, TypeError):
            return None
    
    def _setup_map_event_handlers(self, web_view, player_id, player_tabs_dict):
        # Safety check to prevent segfault
        page = self._safe_get_webview_page(web_view)
        if page is None:
            return
        
        def check_extend_line_request():
            if self._any_map_edit_in_progress():
                return
            # Get the current player's web_view
            if self.operations is None:
                return
            if not hasattr(self, 'current_player_index') or self.current_player_index is None:
                return
            
            current_player = self.operations.get_current_player(self.current_player_index)
            if not current_player:
                return
            
            current_player_id = self.operations.get_player_id(current_player)
            current_player_tabs_dict = self.player_tabs_dict.get(current_player_id)
            if not current_player_tabs_dict:
                return
            
            web_view = current_player_tabs_dict.get(f'map_web_view_{current_player_id}')
            page = self._safe_get_webview_page(web_view)
            if not page:
                return
            
            def handle_result(result):
                if not result or result == "null" or result == "undefined":
                    return
                line_name = str(result).strip().strip('"').strip("'")
                # Consume the request whatever happens, so a rejected click never sticks.
                result_page = self._safe_get_webview_page(web_view)
                if result_page:
                    result_page.runJavaScript(MAP_JS_CLEAR_PENDING_EXTEND_LINE)
                if not line_name:
                    return
                if line_name not in self._player_line_names_including_queued(current_player_id):
                    QMessageBox.warning(self, "Cannot Extend Line", "You can only extend your own lines.")
                    return
                self._start_line_extension_from_popup(current_player_tabs_dict, line_name)

            extend_result_page = self._safe_get_webview_page(web_view)
            if extend_result_page:
                extend_result_page.runJavaScript(MAP_JS_READ_PENDING_EXTEND_LINE, handle_result)
        
        def check_add_station_request():
            if self.operations is None:
                return
            if not hasattr(self, 'current_player_index') or self.current_player_index is None:
                return
            
            current_player = self.operations.get_current_player(self.current_player_index)
            if not current_player:
                return
            
            current_player_id = self.operations.get_player_id(current_player)
            current_player_tabs_dict = self.player_tabs_dict.get(current_player_id)
            if not current_player_tabs_dict:
                return
            
            web_view = current_player_tabs_dict.get(f'map_web_view_{current_player_id}')
            if not web_view or not web_view.page():
                return
            
            def handle_result(result):
                if not result or result == "null" or result == "undefined":
                    return
                try:
                    import json
                    data = json.loads(result) if isinstance(result, str) else result
                    if not data or not isinstance(data, dict):
                        return
                    line_name = data.get('lineName') or data.get('line_name')
                    lat = data.get('lat')
                    lon = data.get('lon')
                    if not line_name or lat is None or lon is None:
                        return
                    line_name = str(line_name).strip()
                    lat, lon = float(lat), float(lon)
                except (json.JSONDecodeError, ValueError, TypeError):
                    return
                if line_name not in self._player_line_names_including_queued(current_player_id):
                    QMessageBox.warning(self, "Cannot Add Station", "You cannot add stations to other players' lines.")
                    if web_view and web_view.page():
                        clear_page = self._safe_get_webview_page(web_view)
                        if clear_page:
                            clear_page.runJavaScript(MAP_JS_CLEAR_PENDING_ADD_STATION)
                    return
                try:
                    grid_x, grid_y = self.operations.convert_click_to_grid(lat, lon)
                except Exception as e:
                    if web_view and web_view.page():
                        clear_page = self._safe_get_webview_page(web_view)
                        if clear_page:
                            clear_page.runJavaScript(MAP_JS_CLEAR_PENDING_ADD_STATION)
                    QMessageBox.warning(self, "Error", f"Cannot add station: {e}")
                    return
                # A station of the Public Transit Authority's right here can be shared: its name joins it.
                shared = self.operations.public_ta_station_near(grid_x, grid_y)
                suggested = shared.name if shared is not None else self._suggest_station_name(grid_x, grid_y, line_name)
                shared_text = (f"\nThe Public Transit Authority's station \"{shared.name}\" is here: keep its name to stop "
                               "there instead, for rent of half that station's upkeep and no upkeep of your own.\n"
                               if shared is not None else '')
                cost = self.operations.calculate_station_cost(
                    1, grid_x, grid_y, player=current_player, station_name=suggested, line_names=[line_name])
                # One dialog: cost, confirmation and the name together (Cancel aborts).
                station_name, ok = QInputDialog.getText(
                    self,
                    "Add Station",
                    f"Build a station on line \"{line_name}\" at the clicked location?\n"
                    f"Cost: ${fmt_money(cost)}.\n{shared_text}\nStation name:",
                    text=suggested,
                )
                if not ok or not station_name.strip():
                    if web_view and web_view.page():
                        clear_page = self._safe_get_webview_page(web_view)
                        if clear_page:
                            clear_page.runJavaScript(MAP_JS_CLEAR_PENDING_ADD_STATION)
                    return
                station_name = station_name.strip()
                try:
                    if (line_name in current_player.get_line_names()
                            and self.operations.point_on_built_line_route(line_name, grid_x, grid_y)):
                        result = self.operations.submit_move(current_player, 'create_station', station_name=station_name, x=grid_x, y=grid_y, line_names=[line_name], immediate=True)
                    else:
                        # Track here still under construction: queue the station (shown grey) to
                        # open once the track under it is built.
                        result = self.operations.submit_move(current_player, 'create_station', station_name=station_name, x=grid_x, y=grid_y, line_names=[line_name])
                        if isinstance(result, dict) and result.get('success') is False:
                            raise ValueError(result.get('error_message') or 'Station could not be queued.')
                    self.update_status_bar()
                    if web_view and web_view.page():
                        clear_page = self._safe_get_webview_page(web_view)
                        if clear_page:
                            clear_page.runJavaScript(MAP_JS_CLEAR_PENDING_ADD_STATION)
                    # Redraw lines/stations in place; a full map reload is slow and drops map state.
                    self._refresh_after_human_line_build()
                except Exception as e:
                    QMessageBox.warning(self, "Error", f"Failed to create station: {e}")
                    if web_view and web_view.page():
                        clear_page = self._safe_get_webview_page(web_view)
                        if clear_page:
                            clear_page.runJavaScript(MAP_JS_CLEAR_PENDING_ADD_STATION)
            
            station_pending_page = self._safe_get_webview_page(web_view)
            if station_pending_page:
                station_pending_page.runJavaScript(MAP_JS_READ_AND_CLEAR_PENDING_ADD_STATION, handle_result)
        
        def check_station_clicked():
            # Get the current player's web_view
            if self.operations is None:
                return
            if not hasattr(self, 'current_player_index') or self.current_player_index is None:
                return
            
            current_player = self.operations.get_current_player(self.current_player_index)
            if not current_player:
                return
            
            current_player_id = self.operations.get_player_id(current_player)
            current_player_tabs_dict = self.player_tabs_dict.get(current_player_id)
            if not current_player_tabs_dict:
                return
            
            web_view = current_player_tabs_dict.get(f'map_web_view_{current_player_id}')
            page = self._safe_get_webview_page(web_view)
            if not page:
                return
            
            # Check for station line click data from JavaScript (atomic read-and-clear to prevent re-processing)
            def handle_station_click(result):
                if not result or result == "null" or result == "undefined" or result is None:
                    return
                
                try:
                    import json
                    if isinstance(result, str):
                        station_data = json.loads(result)
                    else:
                        station_data = result
                    
                    if station_data and isinstance(station_data, dict) and 'lineName' in station_data:
                        line_name = station_data.get('lineName', '')
                        if 'lat' in station_data and 'lon' in station_data:
                            x, y = self.operations.convert_click_to_grid(
                                float(station_data['lat']), float(station_data['lon'])
                            )
                        elif 'x' in station_data and 'y' in station_data:
                            x = round(float(station_data['x']), 6)
                            y = round(float(station_data['y']), 6)
                        else:
                            return
                        lines = self.operations.get_lines_at_point(x, y)
                        if lines:
                            # Filter to only the matching line
                            matching_lines = [(line, name, owner) for line, name, owner in lines if name == line_name]
                            if matching_lines:
                                self.on_line_clicked(x, y, matching_lines)
                except Exception as e:
                    logger.debug("Error handling station click: %s", e)
            
            # Poll for station click data (atomic read-and-clear to prevent infinite dialog loop)
            station_click_page = self._safe_get_webview_page(web_view)
            if station_click_page:
                station_click_page.runJavaScript(
                    "(function(){ var d=window.stationClickData; window.stationClickData=null; return JSON.stringify(d||null); })();",
                    handle_station_click
                )
        
        def check_segment_sell_request():
            if self.operations is None:
                return
            if not hasattr(self, 'current_player_index') or self.current_player_index is None:
                return
            current_player = self.operations.get_current_player(self.current_player_index)
            if not current_player:
                return
            current_player_id = self.operations.get_player_id(current_player)
            current_player_tabs_dict = self.player_tabs_dict.get(current_player_id)
            if not current_player_tabs_dict:
                return
            if not current_player_tabs_dict.get('line_segment_sell_active'):
                return
            if current_player_tabs_dict.get('line_segment_sell_finishing'):
                return
            web_view = current_player_tabs_dict.get(f'map_web_view_{current_player_id}')
            page = self._safe_get_webview_page(web_view)
            if not page:
                return

            def handle_segment_sell(result):
                if not result or result == "null" or result == "undefined":
                    return
                try:
                    import json
                    data = json.loads(result) if isinstance(result, str) else result
                except (json.JSONDecodeError, TypeError):
                    return
                if not data or not isinstance(data, dict):
                    return
                line_name = data.get('lineName') or data.get('line_name')
                points = data.get('points') or []
                if not line_name or len(points) < 2:
                    return
                if line_name not in current_player.get_line_names():
                    QMessageBox.warning(self, "Cannot Sell Segment", "You can only sell segments on your own lines.")
                    clear_page = self._safe_get_webview_page(web_view)
                    if clear_page:
                        clear_page.runJavaScript("window.cancelLineSegmentSell();")
                    self._set_line_segment_sell_active(current_player_tabs_dict, False)
                    return

                current_player_tabs_dict['line_segment_sell_finishing'] = True

                def process_segment_sell():
                    try:
                        grid_points = self.operations.convert_latlon_points_to_grid(points[:2])
                    except Exception as e:
                        QMessageBox.warning(self, "Error", str(e))
                        current_player_tabs_dict['line_segment_sell_finishing'] = False
                        return
                    if len(grid_points) < 2:
                        QMessageBox.warning(self, "Error", "Failed to convert click coordinates.")
                        current_player_tabs_dict['line_segment_sell_finishing'] = False
                        return

                    reply = QMessageBox.question(
                        self,
                        "Confirm Sell Segment",
                        f"Sell/remove the segment of line '{line_name}' between the two clicked points?\n\n"
                        "Stations on the removed segment will be closed. "
                        "If the line is split, two separate lines will remain.",
                        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                        QMessageBox.StandardButton.No,
                    )
                    if reply != QMessageBox.StandardButton.Yes:
                        current_player_tabs_dict['line_segment_sell_finishing'] = False
                        clear_page = self._safe_get_webview_page(web_view)
                        if clear_page:
                            clear_page.runJavaScript("window.cancelLineSegmentSell();")
                        self._set_line_segment_sell_active(current_player_tabs_dict, False)
                        ssb = current_player_tabs_dict.get('sell_segment_btn')
                        csb = current_player_tabs_dict.get('cancel_sell_segment_btn')
                        spl = current_player_tabs_dict.get('sell_segment_points_label')
                        if ssb:
                            ssb.setEnabled(True)
                        if csb:
                            csb.setEnabled(False)
                        if spl:
                            spl.setText("Clicks: 0/2")
                        return

                    try:
                        result = self.operations.submit_move(current_player, 'sell_line_segment', line_name=line_name, point_a=grid_points[0], point_b=grid_points[1])
                    except Exception as e:
                        QMessageBox.warning(self, "Error", str(e))
                        current_player_tabs_dict['line_segment_sell_finishing'] = False
                        return

                    clear_page = self._safe_get_webview_page(web_view)
                    if clear_page:
                        clear_page.runJavaScript("window.cancelLineSegmentSell();")
                    self._set_line_segment_sell_active(current_player_tabs_dict, False)
                    current_player_tabs_dict['line_segment_sell_finishing'] = False
                    ssb = current_player_tabs_dict.get('sell_segment_btn')
                    csb = current_player_tabs_dict.get('cancel_sell_segment_btn')
                    spl = current_player_tabs_dict.get('sell_segment_points_label')
                    if ssb:
                        ssb.setEnabled(True)
                    if csb:
                        csb.setEnabled(False)
                    if spl:
                        spl.setText("Clicks: 0/2")

                    lines_msg = ", ".join(result.get('resulting_lines') or [line_name])
                    refund = int(result.get('refund') or 0)
                    QMessageBox.information(
                        self,
                        "Segment Sold",
                        f"Removed segment from line '{line_name}'. Remaining line: {lines_msg}.\n"
                        f"Refund: ${fmt_money(refund)}",
                    )
                    self._refresh_after_human_line_build()

                QTimer.singleShot(0, process_segment_sell)

            pending_page = self._safe_get_webview_page(web_view)
            if pending_page:
                pending_page.runJavaScript(MAP_JS_READ_AND_CLEAR_PENDING_SEGMENT_SELL, handle_segment_sell)

        def check_duplicate_requests():
            """The map pop-up's Duplicate Line button, and the two clicks of Duplicate Segment."""
            tabs = self.player_tabs_dict.get(player_id) or {}
            if self.operations is None or tabs.get('for_other_player'):
                return
            page = self._safe_get_webview_page(web_view)
            if not page:
                return
            if tabs.get('duplicate_segment_active'):
                page.runJavaScript("window.segmentSellClicks ? window.segmentSellClicks.length : 0;",
                                   lambda n: self._show_duplicate_clicks(player_id, n))
                page.runJavaScript(MAP_JS_READ_AND_CLEAR_PENDING_SEGMENT_SELL,
                                   lambda result: self._duplicate_segment_clicked(player_id, result))
            elif not self._any_map_edit_in_progress():
                page.runJavaScript(MAP_JS_READ_AND_CLEAR_PENDING_DUPLICATE_LINE,
                                   lambda name: self._duplicate_from_map(player_id, name))

        def check_segment_sell_click_count():
            if self.operations is None:
                return
            if not hasattr(self, 'current_player_index') or self.current_player_index is None:
                return
            current_player = self.operations.get_current_player(self.current_player_index)
            if not current_player:
                return
            current_player_id = self.operations.get_player_id(current_player)
            current_player_tabs_dict = self.player_tabs_dict.get(current_player_id)
            if not current_player_tabs_dict or not current_player_tabs_dict.get('line_segment_sell_active'):
                return
            web_view = current_player_tabs_dict.get(f'map_web_view_{current_player_id}')
            page = self._safe_get_webview_page(web_view)
            if not page:
                return

            def handle_count(result):
                if result and str(result).strip().isdigit():
                    count = int(str(result).strip())
                    spl = current_player_tabs_dict.get('sell_segment_points_label')
                    if spl:
                        spl.setText(f"Clicks: {count}/2")

            count_page = self._safe_get_webview_page(web_view)
            if count_page:
                count_page.runJavaScript(
                    "window.segmentSellClicks ? window.segmentSellClicks.length : 0;",
                    handle_count,
                )
        
        def check_point_count():
            if not self._any_map_edit_in_progress():
                return
            def handle_count(result):
                if result and result != "null" and result != "undefined":
                    count_str = str(result).strip()
                    if count_str and count_str.isdigit():
                        count = int(count_str)
                        if self.operations is None:
                            return
                        if not hasattr(self, 'current_player_index') or self.current_player_index is None:
                            return
                        current_player = self.operations.get_current_player(self.current_player_index)
                        if current_player:
                            current_player_id = self.operations.get_player_id(current_player)
                            current_player_tabs_dict = self.player_tabs_dict.get(current_player_id)
                            if current_player_tabs_dict:
                                point_label = current_player_tabs_dict.get('line_points_label')
                                if point_label:
                                    point_label.setText(f"Points: {count}")
            
            page = self._safe_get_webview_page(web_view)
            if page:
                page.runJavaScript("window.getCurrentPointCount ? window.getCurrentPointCount() : 0;", handle_count)
        
        page = self._safe_get_webview_page(web_view)
        if page:
            page.runJavaScript("""
            if (typeof window.pendingExtendLine === 'undefined') {
                window.pendingExtendLine = null;
            }
            if (typeof window.pendingPointCount === 'undefined') {
                window.pendingPointCount = 0;
            }
            if (typeof window.pendingExtendPointCount === 'undefined') {
                window.pendingExtendPointCount = 0;
            }
            if (typeof window.pendingAddStation === 'undefined') {
                window.pendingAddStation = null;
            }
            if (typeof window.pendingStationClicked === 'undefined') {
                window.pendingStationClicked = null;
            }
            if (typeof window.pendingCloseStation === 'undefined') {
                window.pendingCloseStation = null;
            }
            if (typeof window.pendingRenameStation === 'undefined') {
                window.pendingRenameStation = null;
            }
            if (typeof window.getCurrentPointCount === 'undefined') {
                window.getCurrentPointCount = function() {
                    return window.pendingPointCount || 0;
                };
            }
            if (typeof window.getCurrentExtendPointCount === 'undefined') {
                window.getCurrentExtendPointCount = function() {
                    return window.pendingExtendPointCount || 0;
                };
            }
            if (!window.mapEventListenersSet) {
                window.addEventListener('mapLineExtend', function(e) {
                    window.pendingExtendLine = e.detail.lineName;
                });
                window.addEventListener('mapPointClicked', function(e) {
                    window.pendingPointCount = e.detail.count || 0;
                });
                window.addEventListener('mapExtendPointClicked', function(e) {
                    window.pendingExtendPointCount = e.detail.count || 0;
                });
                window.addEventListener('mapSegmentSellClicked', function(e) {
                    window.pendingSegmentSellCount = e.detail.count || 0;
                });
                window.addEventListener('mapAddStation', function(e) {
                    window.pendingAddStation = e.detail.lineName;
                    window.pendingAddStationLat = e.detail.lat;
                    window.pendingAddStationLon = e.detail.lon;
                });
                window.addEventListener('mapStationClicked', function(e) {
                    if (e && e.detail) {
                        window.pendingStationClicked = {
                            lat: e.detail.lat || 0,
                            lon: e.detail.lon || 0
                        };
                    }
                });
                window.addEventListener('mapCloseStation', function(e) {
                    window.pendingCloseStation = e.detail.stationName;
                });
                window.addEventListener('mapExpandStation', function(e) {
                    if (e && e.detail) {
                        window.pendingExpandStation = e.detail;
                    }
                });
                window.addEventListener('mapRenameStation', function(e) {
                    if (e && e.detail) {
                        window.pendingRenameStation = {
                            stationName: e.detail.stationName,
                            lat: e.detail.lat,
                            lon: e.detail.lon
                        };
                    }
                });
                window.mapEventListenersSet = true;
            }
        """)
        
        from PyQt6.QtCore import QTimer
        

        


        
        def check_close_station():
            def handle_close(result):
                if not result or result == "null" or result == "undefined":
                    return
                if self.operations is None:
                    return
                if not hasattr(self, 'current_player_index') or self.current_player_index is None:
                    return
                station_name = str(result).strip().strip('"').strip("'")
                if not station_name:
                    return
                current_player = self.operations.get_current_player(self.current_player_index)
                if not current_player:
                    return
                game_map = self.operations.get_map()
                if not hasattr(game_map, 'stations') or not game_map.stations:
                    return
                station_to_close = None
                for station in game_map.stations:
                    if hasattr(station, 'name') and station.name == station_name:
                        station_to_close = station
                        break
                if station_to_close:
                    result = self.operations.submit_move(current_player, 'close_station', station=station_to_close)
                    if not result.get('success'):
                        QMessageBox.warning(self, "Cannot Close Station", result.get('message', "You cannot close this station."))
                        return
                    QMessageBox.information(self, "Station Closed", f"Station '{station_name}' has been closed.")
                    if web_view and web_view.page():
                        close_station_page = self._safe_get_webview_page(web_view)
                        if close_station_page:
                            close_station_page.runJavaScript("window.pendingCloseStation = null;")
                    self._refresh_after_human_line_build()
            
            close_station_check_page = self._safe_get_webview_page(web_view)
            if close_station_check_page:
                close_station_check_page.runJavaScript("window.pendingCloseStation || null;", handle_close)
        
        def check_expand_station():
            def handle_expand(result):
                if not result or result in ("null", "undefined") or self.operations is None:
                    return
                if getattr(self, 'current_player_index', None) is None:
                    return
                try:
                    import json
                    data = json.loads(result) if isinstance(result, str) else result
                except (ValueError, TypeError):
                    return
                if not isinstance(data, dict):
                    return
                change = self._stop_serving_station_from_map if data.get('stop') else self._expand_station_from_map
                change(
                    str(data.get('stationName') or ''), str(data.get('lineName') or ''),
                    data.get('lat'), data.get('lon'),
                )

            expand_page = self._safe_get_webview_page(web_view)
            if expand_page:
                expand_page.runJavaScript(
                    "(function(){ var d=window.pendingExpandStation; window.pendingExpandStation=null; return JSON.stringify(d||null); })();",
                    handle_expand,
                )

        def check_rename_station():
            def handle_rename(result):
                if not result or result == "null" or result == "undefined":
                    return
                if self.operations is None:
                    return
                if not hasattr(self, 'current_player_index') or self.current_player_index is None:
                    return
                try:
                    import json
                    data = json.loads(result) if isinstance(result, str) else result
                except (json.JSONDecodeError, TypeError):
                    return
                if not data or not isinstance(data, dict):
                    return
                station_name = str(data.get('stationName') or data.get('station_name') or '').strip()
                lat = data.get('lat')
                lon = data.get('lon')
                if lat is None or lon is None:
                    return
                x, y = self.operations.convert_click_to_grid(float(lat), float(lon))
                self._prompt_rename_station(station_name, x, y)
                rename_clear_page = self._safe_get_webview_page(web_view)
                if rename_clear_page:
                    rename_clear_page.runJavaScript("window.pendingRenameStation = null;")

            rename_check_page = self._safe_get_webview_page(web_view)
            if rename_check_page:
                rename_check_page.runJavaScript(
                    "(function(){ var d=window.pendingRenameStation; window.pendingRenameStation=null; return JSON.stringify(d||null); })();",
                    handle_rename,
                )


        
        def check_extend_point_count():
            if self.operations is None or not self._any_map_edit_in_progress():
                return
            if not hasattr(self, 'current_player_index') or self.current_player_index is None:
                return
            current_player = self.operations.get_current_player(self.current_player_index)
            if not current_player:
                return
            current_player_id = self.operations.get_player_id(current_player)
            current_player_tabs_dict = self.player_tabs_dict.get(current_player_id)
            if not current_player_tabs_dict:
                return
            
            extend_line_points_label = current_player_tabs_dict.get('extend_line_points_label')
            if not extend_line_points_label:
                return
            
            web_view = current_player_tabs_dict.get(f'map_web_view_{current_player_id}')
            if not web_view:
                web_view = self.map_web_view
            
            def handle_count(count_str):
                if count_str and count_str != "null" and count_str != "undefined":
                    count_str = str(count_str).strip()
                    if count_str and count_str.isdigit():
                        count = int(count_str)
                        if extend_line_points_label:
                            extend_line_points_label.setText(f"Points: {count}")
            
            extend_page = self._safe_get_webview_page(web_view)
            if extend_page:
                extend_page.runJavaScript("window.getCurrentExtendPointCount ? window.getCurrentExtendPointCount() : 0;", handle_count)
        

        def check_snap_requests():
            # Snap to streets: answer the points the map asked about since the last look.
            if not self._any_map_edit_in_progress():
                return
            snap_page = self._safe_get_webview_page(web_view)
            if snap_page:
                snap_page.runJavaScript(
                    "window.takeSnapRequests ? JSON.stringify(window.takeSnapRequests()) : '[]';",
                    lambda result: self._answer_snap_requests(player_id, result))

        self._register_map_polls(player_id, (
            (100, check_snap_requests),
            (500, check_extend_line_request),
            (200, check_point_count),
            (500, check_add_station_request),
            (200, check_station_clicked),
            (300, check_segment_sell_request),
            (300, check_duplicate_requests),
            (200, check_segment_sell_click_count),
            (500, check_close_station),
            (500, check_rename_station),
            (500, check_expand_station),
            (200, check_extend_point_count),
        ))
    
    def _generate_simple_map_html_no_webengine(self, game_map) -> str:
        """Generate static HTML map for QTextBrowser fallback when WebEngine is unavailable. No JavaScript."""
        import math
        center_lat = getattr(game_map, 'map_center_lat', None) or 40.7128
        center_lon = getattr(game_map, 'map_center_lon', None) or -74.0060
        zoom = 11

        def latlon_to_tile(lat, lon, z):
            n = 2 ** z
            x = int((lon + 180) / 360 * n) % n
            lat_rad = math.radians(max(-85, min(85, lat)))
            y = int((1 - math.asinh(math.tan(lat_rad)) / math.pi) / 2 * n)
            return x, y

        cx, cy = latlon_to_tile(center_lat, center_lon, zoom)
        tiles = []
        for dy in range(-2, 3):
            for dx in range(-2, 3):
                tx, ty = (cx + dx) % (2 ** zoom), cy + dy
                if 0 <= ty < (2 ** zoom):
                    url = f"https://tile.openstreetmap.org/{zoom}/{tx}/{ty}.png"
                    tiles.append(f'<img src="{url}" width="256" height="256" style="display:block;float:left;">')
        tiles_html = "".join(tiles)
        return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Map</title></head>
<body style="margin:0;padding:8px;font-family:sans-serif;background:#ddd;">
<div style="max-width:1280px;overflow:auto;">
{tiles_html}
</div>
<div style="clear:both;padding:8px;font-size:12px;color:#666;">
Static map (PyQt6-WebEngine not available). Run: poetry install && poetry run python main.py for full map.
</div>
</body></html>"""

    def _generate_osm_map_html_timeout_placeholder(self) -> str:
        return osm_map_html_timeout_placeholder()

    def _generate_osm_map_html(self, game_map, deadline: float = None) -> str:
        """Generate HTML for OSM map. If deadline (time.time() value) is set and exceeded, returns timeout placeholder."""
        import json
        import time

        from player_colors import PLAYER_COLORS_HEX

        start_time = time.time()
        if deadline is None:
            deadline = start_time + (MAP_REFRESH_MAX_MS / 1000.0)
        logger.debug("_generate_osm_map_html called (deadline in %.1fs)", max(0, deadline - time.time()))

        view = compute_map_view_config(game_map)

        population_data = []
        if self.operations is not None:
            population_data = self.operations.get_population_points_for_display(game_map)
        population_data = filter_population_within_bounds(
            population_data, view.min_lat, view.max_lat, view.min_lon, view.max_lon,
        )
        logger.debug("Filtered to %d population points within map bounds", len(population_data))

        lines_data = []
        if view.grid_size > 0 and self.operations is not None:
            lines_data = self._build_map_lines_overlay_data(game_map)
            QApplication.processEvents()
            if time.time() > deadline:
                logger.warning("Map HTML generation aborted during lines (timeout)")
                return self._generate_osm_map_html_timeout_placeholder()

        if time.time() > deadline:
            logger.warning("Map HTML generation aborted before stations (timeout)")
            return self._generate_osm_map_html_timeout_placeholder()

        stations_data = []
        if self.operations is not None and view.grid_size > 0:
            current_player = None
            try:
                current_player = self.operations.get_current_player(self.current_player_index)
            except Exception:
                pass
            stations_data = self._with_station_owners(self.operations.get_stations_for_map_display(
                game_map, current_player=current_player,
            ))

        current_year = 1830
        if self.operations is not None:
            try:
                current_year = self.operations.get_year()
            except Exception:
                pass
        roads_data = build_roads_overlay_data(game_map, view, current_year, MAP_DISPLAY_MAX_ROADS)

        elapsed_time = time.time() - start_time
        total_points = sum(len(road.get('points', [])) for road in roads_data) if roads_data else 0
        logger.debug(
            "Generated HTML in %.2fs: %d roads (%d points), %d population points, %d lines",
            elapsed_time, len(roads_data), total_points, len(population_data), len(lines_data),
        )
        if elapsed_time > 5.0:
            logger.warning("Map HTML generation took %.2fs (target: < 5s)", elapsed_time)

        for _ in range(5):
            QApplication.processEvents()

        if not (hasattr(self, 'view_show_population_action') and self.view_show_population_action.isChecked()):
            population_data = []
        if hasattr(self, 'view_show_lines_action') and not self.view_show_lines_action.isChecked():
            lines_data = []
        try:
            population_json = json.dumps(population_data if population_data else [])
            QApplication.processEvents()
            lines_json = json.dumps(lines_data if lines_data else [])
            QApplication.processEvents()
            roads_json = json.dumps(roads_data if roads_data else [])
            QApplication.processEvents()
            stations_json = json.dumps(stations_data if stations_data else [])
            QApplication.processEvents()
        except Exception as e:
            logger.warning("JSON serialization failed: %s, using empty arrays", e)
            population_json = lines_json = roads_json = stations_json = "[]"

        leaflet_css, leaflet_js = _get_embedded_leaflet()
        html = build_osm_map_html(
            view=view,
            leaflet_css=leaflet_css,
            leaflet_js=leaflet_js,
            population_json=population_json,
            lines_json=lines_json,
            roads_json=roads_json,
            stations_json=stations_json,
            player_colors_hex_json=json.dumps(PLAYER_COLORS_HEX),
            special_locations_json=json.dumps(self._map_special_locations_data(game_map)),
            player_names_json=json.dumps(self._map_player_names()),
            historic_scripts=historic_streets_scripts(game_map),
            current_year=current_year,
            street_changes_json=self._map_street_changes_json(game_map),
            place_labels_json=json.dumps(map_place_labels(game_map)),
        )
        QApplication.processEvents()
        return html

    def _map_street_changes_json(self, game_map) -> str:
        """The streets standing this year where they are not history's, for the drawn background."""
        from street_growth import changes_for_drawing
        year = self.operations.get_year() if self.operations else getattr(game_map, 'start_year', 1830)
        return changes_for_drawing(game_map, int(year))

    def _map_player_names(self) -> dict:
        """{player id: name} of the companies still playing (the map key lists their lines)."""
        if not self.operations:
            return {}
        try:
            return {str(self.operations.get_player_id(p)): str(self.operations.get_player_name(p))
                    for p in self.operations.get_players() if not self.operations.is_player_eliminated(p)}
        except TypeError:  # (operations stand-ins without players)
            return {}

    def _map_special_locations_data(self, game_map) -> list:
        """The map's special locations open this year (airports, landmark towers...) for drawing."""
        try:
            from special_locations import map_markers
            year = self.operations.get_year() if self.operations else getattr(game_map, 'start_year', 1830)
            return map_markers(game_map, int(year))
        except Exception:
            return []

    # Rows of the Finance tab's money columns: (label, summary key, sign). Sign +1 is income,
    # -1 an expense; None is a section heading.
    _FINANCE_ROWS = (
        ("Income", None, None),
        ("Line profit", 'profit', 1),
        ("Rent received", 'rent_received', 1),
        ("Government grant", 'government_grant', 1),
        ("Expenses", None, None),
        ("Trainset maintenance", 'trainset_maintenance', -1),
        ("Resource charge", 'resource_charge', -1),
        ("Line maintenance", 'line_maintenance', -1),
        ("Rent paid", 'rent_paid', -1),
        ("Wealth tax", 'wealth_tax', -1),
        ("Property tax", 'property_tax', -1),
        ("Income tax", 'income_tax', -1),
        ("Worker costs", 'worker_costs', -1),
    )

    def _fill_finance_column(self, layout, summary: dict, loan_payments: int, net_label: str) -> None:
        """One money column of the Finance tab: an item | amount table with income, expenses,
        loan payments and the net."""
        self._clear_layout_widgets(layout)
        grid = QGridLayout()
        grid.setColumnStretch(0, 1)
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(1)
        row = 0

        def add(label, amount=None, bold=False, color=None, indent=True):
            nonlocal row
            name = QLabel(("  " if indent and amount is not None else "") + label)
            style = "font-weight: bold;" if bold else ""
            name.setStyleSheet(style)
            grid.addWidget(name, row, 0)
            if amount is not None:
                value = QLabel(f"-${-amount:,}" if amount < 0 else f"${amount:,}")
                value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                value.setStyleSheet(style + (f"color: {color};" if color else ""))
                grid.addWidget(value, row, 1)
            row += 1

        for label, key, _sign in self._FINANCE_ROWS:
            if key is None:
                add(label, bold=True)
            else:
                add(label, int(summary.get(key, 0) or 0))
        if loan_payments:
            add("Loan payments", int(loan_payments))
        net = int(summary.get('net', 0) or 0) - int(loan_payments or 0)
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        grid.addWidget(line, row, 0, 1, 2)
        row += 1
        add(net_label, net, bold=True, color=("#1a7f37" if net >= 0 else "#c62828"), indent=False)
        holder = QWidget()
        holder.setLayout(grid)
        layout.addWidget(holder)

    def _schedule_fare_forecast(self) -> None:
        """A fare changed: once the slider has settled (FARE_FORECAST_DELAY_MS), run the ridership
        forecast again and refresh the Finance tab's figures for this year and next year, whether
        or not the tab is on screen."""
        timer = getattr(self, '_fare_forecast_timer', None)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(self._run_fare_forecast)
            self._fare_forecast_timer = timer
        timer.start(self.FARE_FORECAST_DELAY_MS)

    FARE_FORECAST_DELAY_MS = 400

    def _run_fare_forecast(self) -> None:
        self._force_finance_refresh = True
        try:
            self.DisplayFinanceTab()
        finally:
            self._force_finance_refresh = False

    def _refresh_finance_now(self) -> None:
        """The Finance tab's Refresh button: work the showing Finance tab's figures out again."""
        self._force_finance_refresh = True
        try:
            self.DisplayFinanceTab()
        finally:
            self._force_finance_refresh = False

    def _finance_state_key(self, player) -> tuple:
        """What the Finance tab's figures depend on, cheaply: the year, the moves made so far and
        the company's money and lines. When it changes the figures may be out of date."""
        ops = self.operations
        log = ops.__dict__.get('move_log') or []
        try:
            money = int(ops.get_player_money(player))
            lines = tuple(player.get_line_names() or [])
        except Exception:
            money, lines = 0, ()
        return (int(ops.get_year()), len(log), id(log[-1]) if log else None, money, lines)

    def _set_finance_status(self, player_tabs_dict, text: str) -> None:
        label = player_tabs_dict.get('finance_status_label')
        if label is not None:
            try:
                label.setText(text)
            except RuntimeError:
                pass

    def _finance_tab_hidden(self, player_tabs_dict) -> bool:
        """True when the window is on screen but this player's Finance tab is not: its forecast
        (seconds of ridership work) can wait until the tab is opened."""
        tab = player_tabs_dict.get('finance_tab')
        shown = self.isVisible() or player_tabs_dict.get('for_other_player')
        return bool(tab is not None and shown and not tab.isVisible())

    def _refresh_opened_main_tab(self) -> None:
        """A main tab was opened: refresh what it shows (a company's open list, the News Log)."""
        tabs = getattr(self, 'tabs', None)
        if tabs is None or not self.operations:
            return
        try:
            title = tabs.tabText(tabs.currentIndex())
            widget = tabs.currentWidget()
        except RuntimeError:
            return
        if title == "News Log" and hasattr(self, '_refresh_news_log_tab'):
            self._refresh_news_log_tab()
            return
        for pid, d in (getattr(self, 'player_tabs_dict', None) or {}).items():
            if isinstance(d, dict) and d.get('player_tabs') is not None:
                try:
                    inside = (d['player_tabs'] is widget or widget.isAncestorOf(d['player_tabs'])) and d['player_tabs'].isVisible()
                except RuntimeError:
                    continue
                if inside:
                    self._refresh_opened_subtab(pid)
                    return

    def _refresh_assets_now(self, name: str, player) -> None:
        """Make one of the Assets lists again even while the player is clicking (its Refresh button,
        its tab being opened, or a new game's tabs)."""
        before = getattr(self, '_assets_refresh_now', False)
        self._assets_refresh_now = True
        try:
            getattr(self, name)(player)
        finally:
            self._assets_refresh_now = before

    def _refresh_waiting_assets(self) -> None:
        """Make the Assets lists that waited for the clicking to stop, if it has."""
        waiting = getattr(self, '_assets_waiting', None) or {}
        if not waiting or not self.operations:
            return
        watcher = _click_watcher()
        wait = watcher.seconds_to_wait() if watcher is not None else 0.0
        if wait > 0:
            self._assets_timer.start(int(wait * 1000) + 20)
            return
        self._assets_waiting = {}
        players = {self.operations.get_player_id(p): p for p in self.operations.get_players()}
        for player_id, name in waiting:
            if player_id in players:
                try:
                    self._refresh_assets_now(name, players[player_id])
                except Exception:
                    logger.exception("Refreshing %s failed", name)

    def _refresh_opened_subtab(self, player_id) -> None:
        """Refresh the Lines, Workers or Rolling Stock list now showing in a company's tab, which was
        just opened: at once, though the click that opened it was only now."""
        d = self.player_tabs_dict.get(player_id) if hasattr(self, 'player_tabs_dict') else None
        if not isinstance(d, dict) or not self.operations:
            return
        player = next((p for p in self.operations.get_players() if self.operations.get_player_id(p) == player_id), None)
        if player is None:
            return
        try:
            shown = None
            tabs = d.get('player_tabs')
            if tabs is not None:
                shown = tabs.currentWidget()
            if shown is not None and shown is d.get('assets_tab'):
                sub = d.get('assets_subtabs')
                shown = sub.currentWidget() if sub is not None else None
            if shown is None:
                return
            if shown is d.get('lines_tab'):
                self._refresh_assets_now('DisplayLinesControls', player)
            elif shown is d.get('rolling_stock_tab'):
                self._refresh_assets_now('DisplayRollingStockInfo', player)
            elif shown is d.get('workers_tab'):
                self._refresh_assets_now('DisplayWorkersControls', player)
        except RuntimeError:
            return   # (the tab was closed)

    def _on_finance_tab_shown(self):
        """The Finance tab was opened: fill it if its figures for this year were not worked out
        yet; otherwise keep them and say whether things have changed
        since (the Refresh button works them out again). Runs once the tab is on screen."""
        QTimer.singleShot(0, self.DisplayFinanceTab)

    def _refresh_finance_if_showing(self) -> None:
        """A main tab or company tab was switched: if a Finance tab is now showing, redo it."""
        def check():
            for d in (getattr(self, 'player_tabs_dict', None) or {}).values():
                tab = d.get('finance_tab') if isinstance(d, dict) else None
                try:
                    if tab is not None and tab.isVisible():
                        self.DisplayFinanceTab()
                        return
                except RuntimeError:
                    continue
        QTimer.singleShot(0, check)

    FINANCE_LOADING_KEYS = ('finance_this_year_layout', 'finance_next_year_layout',
                            'earnings_layout', 'loans_list_layout')

    def _show_finance_loading(self, player_tabs_dict) -> None:
        """Put Loading... in every section of one Finance tab."""
        for key in self.FINANCE_LOADING_KEYS:
            layout = player_tabs_dict.get(key)
            if layout is not None:
                self._clear_layout_widgets(layout)
                layout.addWidget(QLabel("Loading..."))
        label = player_tabs_dict.get('loan_terms_label')
        if label is not None:
            label.setText("Loading...")

    def DisplayFinanceTab(self):
        """Update Finance tab for all players: this year, next year predicted, the earnings
        report, active loans and borrowing, in side-by-side columns (AI finances are in AI Watch tab).

        The forecasts run the ridership calculation, so a Finance tab that is not on screen is only
        marked out of date, and filled when it is opened. The riders are worked out on a background
        thread (_finance_forecasts_ready); while AIs take their turns, the forecasts they started
        with are shown. The sections are filled in turn, the window repainted between them."""
        if not self.operations or not hasattr(self, 'player_tabs_dict') or not self.player_tabs_dict:
            return
        first_value = next(iter(self.player_tabs_dict.values()))
        if not isinstance(first_value, dict):
            return
        # The year is ending: the refresh after it fills the tab with the new year's figures.
        if getattr(self, '_advance_year_in_progress', False):
            for d in self.player_tabs_dict.values():
                if isinstance(d, dict) and d.get('finance_this_year_layout') is not None:
                    d['finance_stale'] = True
                    if not self._finance_tab_hidden(d):
                        self._show_finance_loading(d)
            return
        year = self.operations.get_year()
        players = self.operations.get_players()
        jobs = []
        for player_id, player_tabs_dict in self.player_tabs_dict.items():
            if not isinstance(player_tabs_dict, dict):
                continue
            this_year_layout = player_tabs_dict.get('finance_this_year_layout')
            next_year_layout = player_tabs_dict.get('finance_next_year_layout')
            if this_year_layout is None or next_year_layout is None:
                continue
            # (a forced refresh is about the player's own figures; other companies' tabs only if showing)
            forced = getattr(self, '_force_finance_refresh', False) and not (
                player_tabs_dict.get('for_other_player') and self._finance_tab_hidden(player_tabs_dict))
            if self._finance_tab_hidden(player_tabs_dict) and not forced:
                player_tabs_dict['finance_stale'] = True
                continue
            player = next((p for p in players if self.operations.get_player_id(p) == player_id), None)
            if not player:
                continue
            # The forecasts take seconds: figures already worked out this year are kept (the
            # Refresh button, a fare change or a new year work them out again).
            filled = player_tabs_dict.get('finance_filled_key')
            if (not forced and filled is not None and filled == self._finance_state_key(player)
                    and (self._ai_turns_running() or not player_tabs_dict.get('finance_during_ai_turns'))):
                player_tabs_dict['finance_stale'] = False
                continue   # (nothing has changed since they were worked out)
            player_tabs_dict['finance_stale'] = False
            # (figures already there stay until the new ones are ready)
            if filled is None or filled[0] != year:
                self._show_finance_loading(player_tabs_dict)
            self._set_finance_status(player_tabs_dict, "Working out the forecasts...")
            jobs.append((player, player_tabs_dict))
        if not jobs:
            return
        self._finance_generation = getattr(self, '_finance_generation', 0) + 1
        generation = self._finance_generation
        ais_playing = self._ai_turns_running()
        # Refresh or a new fare while AIs take their turns: the riders of the network as it is now.
        fresh = self._finance_fresh = bool(ais_playing and getattr(self, '_force_finance_refresh', False))

        def this_year(player, d):
            # Forecasts from today's network: riders, the fares riders will accept, population
            # growth, aging vehicles, wages, taxes and the loan payments still due. Shown next to
            # last year's earnings (_refresh_earnings_report).
            try:
                s = self.operations.get_player_financial_forecast(player, 1)
            except Exception as e:
                logger.debug("Finance forecast failed: %s", e)
                s = {}
            d['_this_year_forecast'] = s

        def next_year(player, d):
            try:
                s_next = self.operations.get_player_financial_forecast(player, 2)
            except Exception as e:
                logger.debug("Finance forecast failed: %s", e)
                s_next = None
            layout = d['finance_next_year_layout']
            if s_next is None:
                self._clear_layout_widgets(layout)
                layout.addWidget(QLabel("No prediction available."))
            else:
                self._fill_finance_column(layout, s_next, int(s_next.get('loan_payments', 0) or 0),
                                          f"Net ({year + 1}, predicted)")

        def done(player, d):
            d['finance_filled_key'] = self._finance_state_key(player)
            d['finance_during_ai_turns'] = ais_playing
            self._set_finance_status(d, f"Figures for {year} as of the last refresh. They are updated again once the "
                                        f"other companies have taken their turns." if fresh else
                                     f"Figures for {year}, with riders as the year began. Press Refresh for riders as "
                                        f"things are now." if ais_playing else
                                     f"Figures for {year} as of the last refresh.")

        steps = []
        for player, d in jobs:
            steps += [(this_year, player, d), (self._refresh_earnings_report, player, d),
                      (next_year, player, d), (self._refresh_loans_section, player, d),
                      (done, player, d)]

        def run(index):
            if generation != getattr(self, '_finance_generation', 0) or not self.operations:
                return   # a newer refresh took over
            if index >= len(steps):
                try:
                    self._strip_other_player_controls()
                except Exception:
                    logger.debug("could not hide other-player controls", exc_info=True)
                return
            fn, player, d = steps[index]
            try:
                fn(player, d)
            except RuntimeError:
                return   # the tab was closed (its widgets are gone)
            except Exception:
                logger.exception("Finance tab section failed")
            QTimer.singleShot(0, lambda: run(index + 1))

        def start():
            if generation != getattr(self, '_finance_generation', 0) or not self.operations:
                return   # a newer refresh took over
            if self._finance_forecasts_ready():
                run(0)
            else:
                QTimer.singleShot(60, start)

        QTimer.singleShot(0, start)

    def _finance_forecasts_ready(self) -> bool:
        """True once the riders the Finance forecasts need are worked out, starting that on a
        background thread when nobody is doing it yet. (A network client asks its server.)"""
        ops = self.operations
        if self.is_network_mode or not hasattr(ops, 'prepare_forecasts'):
            return True
        thread = getattr(self, '_ai_in_year_thread', None)
        if thread is not None and thread.isRunning():
            if getattr(self, '_finance_fresh', False) and getattr(ops, 'hold_forecasts', False):
                worker = getattr(self, '_forecast_thread', None)
                if worker is not None and worker.isRunning():
                    return False
                if getattr(worker, 'generation', None) == self._finance_generation:
                    return True
                self._forecast_thread = worker = ForecastThread(ops, fresh=True)
                worker.generation = self._finance_generation
                worker.start()
                return False
            # (the AI thread works them out before the first AI's turn, then holds them)
            return bool(getattr(ops, 'hold_forecasts', False)) or ops.forecasts_ready()
        if ops.forecasts_ready():
            return True
        worker = getattr(self, '_forecast_thread', None)
        if worker is not None and worker.isRunning():
            return False
        if worker is not None and worker.operations is ops and getattr(worker, 'year', None) == (
                ops.get_year(), ops._line_service_signature()):
            return True    # (it has tried and could not: show what there is)
        self._forecast_thread = worker = ForecastThread(ops)
        worker.year = (ops.get_year(), ops._line_service_signature())
        worker.start()
        return False

    # Earnings rows: (label, key in the settled report, key in this year's forecast, is a cost).
    _EARNINGS_ROWS = (
        ("Fares", 'fares', 'profit', False),
        ("Rent received", 'rent_received', 'rent_received', False),
        ("Government grant", 'grant', 'government_grant', False),
        ("Running (fuel, crew, wear)", 'running', 'resource_charge', True),
        ("Line upkeep", 'line_upkeep', 'line_maintenance', True),
        ("Rent paid", 'rent_paid', 'rent_paid', True),
        ("Vehicle upkeep", 'vehicle_upkeep', 'trainset_maintenance', True),
        ("Workers", 'workers', 'worker_costs', True),
        ("Wealth tax", 'wealth_tax', 'wealth_tax', True),
        ("Property tax", 'property_tax', 'property_tax', True),
        ("Income tax", 'income_tax', 'income_tax', True),
    )

    def _refresh_earnings_report(self, player, player_tabs_dict) -> None:
        """Finance tab: one table with the year just settled (the earnings report) next to this
        year's expectation, item by item, then each line's expected riders, fares, running costs,
        upkeep and net for next year (Operations.forecast_player_lines), best first."""
        layout = player_tabs_dict.get('earnings_layout')
        if layout is None:
            return
        self._clear_layout_widgets(layout)
        report = self.operations.get_player_earnings_report(player) or {}
        forecast = player_tabs_dict.get('_this_year_forecast') or {}
        year = self.operations.get_year()

        def money(v):
            v = int(v or 0)
            return f"-${-v:,}" if v < 0 else f"${v:,}"
        t = report.get('totals') or {}
        grid = QGridLayout()
        grid.setColumnStretch(0, 1)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(1)
        settled = report.get('year')
        heads = ("", f"{settled} (previous year)" if settled else "Previous year", f"{year} (expected)")
        for c, head in enumerate(heads):
            h = QLabel(f"<i>{head}</i>")
            if c:
                h.setAlignment(Qt.AlignmentFlag.AlignRight)
            grid.addWidget(h, 0, c)
        r = 1
        for label, rkey, fkey, is_cost in self._EARNINGS_ROWS:
            last = int(t.get(rkey, 0) or 0) if t else None
            now = int(forecast.get(fkey, 0) or 0) if forecast else None
            if is_cost:
                last = -last if last is not None else None
                now = -abs(now) if now is not None else None
            if rkey in ('grant', 'rent_received', 'rent_paid') and not last and not now:
                continue
            grid.addWidget(QLabel(label), r, 0)
            for c, v in ((1, last), (2, now)):
                cell = QLabel(money(v) if v is not None else "—")
                cell.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                cell.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                grid.addWidget(cell, r, c)
            r += 1
        loan_payments = int(forecast.get('loan_payments', 0) or 0) if forecast else 0
        if loan_payments:
            grid.addWidget(QLabel("Loan payments"), r, 0)
            cell = QLabel(money(-loan_payments))
            cell.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            grid.addWidget(cell, r, 2)
            r += 1
        rule = QFrame()
        rule.setFrameShape(QFrame.Shape.HLine)
        grid.addWidget(rule, r, 0, 1, 3)
        r += 1
        grid.addWidget(QLabel("<b>Net</b>"), r, 0)
        nets = ((1, int(t.get('net', 0) or 0) if t else None),
                (2, int(forecast.get('net', 0) or 0) - loan_payments if forecast else None))
        for c, net in nets:
            cell = QLabel(f"<b>{money(net)}</b>" if net is not None else "—")
            cell.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            if net is not None:
                cell.setStyleSheet(f"color: {'#1a7f37' if net >= 0 else '#c62828'};")
            grid.addWidget(cell, r, c)
        holder = QWidget()
        holder.setLayout(grid)
        layout.addWidget(holder)
        if not t:
            layout.addWidget(QLabel("There is no previous year yet."))
        try:
            by_line = self.operations.forecast_player_lines(player, 2) or {}
        except Exception as e:
            logger.debug("Line forecast failed: %s", e)
            by_line = {}
        lines = by_line.get('lines') or []
        if not lines:
            return
        layout.addWidget(QLabel(f"<b>By line, {by_line.get('year', year + 1)} (predicted)</b> "
                                "(fares - running - upkeep, with any rent)"))
        table = QGridLayout()
        table.setHorizontalSpacing(6)
        table.setVerticalSpacing(1)
        for c, head in enumerate(("Line", "Riders", "Fares", "Running", "Upkeep", "Net")):
            h = QLabel(f"<i>{head}</i>")
            if c:
                h.setAlignment(Qt.AlignmentFlag.AlignRight)
            table.addWidget(h, 0, c)
        for i, ln in enumerate(lines, start=1):
            cells = (ln.get('name', ''), f"{self.operations.displayed_riders(int(ln.get('riders', 0) or 0)):,}",
                     money(ln.get('fares')), money(-int(ln.get('running', 0) or 0)),
                     money(-int(ln.get('upkeep', 0) or 0)), money(ln.get('net')))
            for c, text in enumerate(cells):
                cell = QLabel(text)
                if c:
                    cell.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if c == 5:
                    cell.setStyleSheet(f"color: {'#1a7f37' if int(ln.get('net', 0) or 0) >= 0 else '#c62828'};")
                table.addWidget(cell, i, c)
        holder = QWidget()
        holder.setLayout(table)
        layout.addWidget(holder)

    def _refresh_give_money_section(self, player, player_tabs_dict) -> None:
        """Finance tab: the Give money column (other companies still playing, up to all your cash)."""
        combo = player_tabs_dict.get('give_recipient_combo')
        spin = player_tabs_dict.get('give_amount_spin')
        btn = player_tabs_dict.get('give_money_btn')
        if combo is None or spin is None:
            return
        chosen = combo.currentData()
        combo.blockSignals(True)
        combo.clear()
        my_id = self.operations.get_player_id(player)
        for other in self.operations.get_players():
            pid = self.operations.get_player_id(other)
            if pid != my_id and not self.operations.is_player_eliminated(other):
                combo.addItem(self.operations.get_player_name(other), pid)
        if chosen is not None:
            index = combo.findData(chosen)
            if index >= 0:
                combo.setCurrentIndex(index)
        combo.blockSignals(False)
        cash = max(0, int(self.operations.get_player_money(player)))
        spin.setRange(0, cash)
        if btn is not None:
            btn.setEnabled(combo.count() > 0 and cash > 0)

    def _on_give_money_clicked(self, player) -> None:
        tabs = self.player_tabs_dict.get(self.operations.get_player_id(player)) or {}
        combo, spin = tabs.get('give_recipient_combo'), tabs.get('give_amount_spin')
        if combo is None or spin is None or combo.currentData() is None:
            return
        recipient = self.operations.get_player_by_id(combo.currentData())
        amount = int(spin.value())
        reply = QMessageBox.question(
            self, "Give Money",
            f"Give ${amount:,} to {self.operations.get_player_name(recipient)}? This cannot be undone.",
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        result = self.operations.submit_move(player, 'give_money', recipient=recipient, amount=amount)
        if not result.get('success'):
            QMessageBox.warning(self, "Give Money", result.get('message', ''))
        else:
            self.add_message(result['message'])
            spin.setValue(0)
        self._refresh_finance_now()   # (loans and gifts change the forecasts)
        self.update_status_bar()

    def _refresh_loans_section(self, player, player_tabs_dict) -> None:
        """Finance tab: the Active loans column (one card per loan, with Repay) and the
        Borrow column's limit and terms. (Another player's tab has the loans only.)"""
        read_only = bool(player_tabs_dict.get('for_other_player'))
        self._refresh_give_money_section(player, player_tabs_dict)
        list_layout = player_tabs_dict.get('loans_list_layout')
        spin = player_tabs_dict.get('loan_amount_spin')
        if list_layout is None or (spin is None and not read_only):
            return
        self._clear_layout_widgets(list_layout)
        loans = self.operations.get_player_loans(player)
        if not loans:
            list_layout.addWidget(QLabel("No active loans."))
        else:
            owed = sum(int(l['balance']) for l in loans)
            yearly = sum(int(l['payment']) for l in loans)
            total = QLabel(f"<b>Total owed: ${owed:,}</b><br>Payments: ${yearly:,} a year")
            list_layout.addWidget(total)
        for index, loan in enumerate(loans):
            term = int(loan.get('years', 10) or 10)
            left = max(0, term - int(loan.get('payments_made', 0) or 0))
            card = QFrame()
            card.setObjectName("loanCard")
            card.setStyleSheet("QFrame#loanCard { border: 1px solid palette(mid); border-radius: 4px; }")
            card_layout = QVBoxLayout()
            card_layout.setContentsMargins(6, 4, 6, 4)
            card.setLayout(card_layout)
            info = QLabel(
                f"<b>${loan['balance']:,}</b> owed of ${loan['principal']:,}<br>"
                f"{loan['rate'] * 100:.1f}% interest · ${loan['payment']:,}/year<br>"
                f"Taken {loan['year_taken']} for {term} years<br>"
                f"{left} payment{'s' if left != 1 else ''} left")
            info.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            card_layout.addWidget(info)
            if not read_only:
                repay_btn = QPushButton("Repay")
                repay_btn.setToolTip("Pay off this loan now from your money.")
                repay_btn.clicked.connect(lambda _c=False, p=player, i=index: self._on_repay_loan_clicked(p, i))
                card_layout.addWidget(repay_btn, 0, Qt.AlignmentFlag.AlignLeft)
            list_layout.addWidget(card)
        if read_only:
            return
        offer = self.operations.get_loan_offer(player, 0)
        spin.blockSignals(True)
        spin.setRange(0, max(0, int(offer['maximum'])))
        # Keep the amount within today's limits (the minimum rises with inflation and debt).
        if offer['maximum'] >= offer['minimum'] and spin.value() < offer['minimum']:
            spin.setValue(int(offer['minimum']))
        spin.blockSignals(False)
        btn = player_tabs_dict.get('take_loan_btn')
        if btn is not None:
            btn.setEnabled(offer['maximum'] >= offer['minimum'] and not getattr(player, 'loans_blacklisted', False))
        group = player_tabs_dict.get('borrow_group')
        if group is not None:
            import loans
            group.setTitle(f"Borrow from the {loans.bank_name(self.operations)}")
        self._update_loan_terms(player)

    def _update_loan_terms(self, player) -> None:
        tabs = self.player_tabs_dict.get(self.operations.get_player_id(player)) or {}
        spin, label = tabs.get('loan_amount_spin'), tabs.get('loan_terms_label')
        if spin is None or label is None:
            return
        offer = self.operations.get_loan_offer(player, spin.value(), self._loan_years(tabs))
        if offer['allowed']:
            label.setText(
                f"Interest {offer['rate'] * 100:.1f}% a year (estimated chance you repay: "
                f"{offer['chance'] * 100:.0f}%). ${offer['payment']:,} a year for {offer['years']} years. "
                f"Stay in debt for too long and the {__import__('loans').bank_name(self.operations)} "
                f"will seize your assets.")
        else:
            label.setText(offer.get('reason', ''))

    @staticmethod
    def _loan_years(tabs) -> int:
        years_spin = tabs.get('loan_years_spin')
        from game_presets import LOAN_TERM_YEARS
        return years_spin.value() if years_spin is not None else LOAN_TERM_YEARS

    def _on_take_loan_clicked(self, player) -> None:
        tabs = self.player_tabs_dict.get(self.operations.get_player_id(player)) or {}
        spin = tabs.get('loan_amount_spin')
        if spin is None:
            return
        offer = self.operations.get_loan_offer(player, spin.value(), self._loan_years(tabs))
        if not offer['allowed']:
            QMessageBox.warning(self, "Loan", offer.get('reason', 'No loan available.'))
            return
        reply = QMessageBox.question(
            self, "Take Loan",
            f"Borrow ${offer['amount']:,} from the {__import__('loans').bank_name(self.operations)} "
            f"at {offer['rate'] * 100:.1f}%?\n\n"
            f"You will pay ${offer['payment']:,} a year for {offer['years']} years.",
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        result = self.operations.submit_move(player, 'take_loan', amount=offer['amount'], years=offer['years'])
        if not result.get('success'):
            QMessageBox.warning(self, "Loan", result.get('message', ''))
        else:
            self.add_message(result['message'])
        self._refresh_finance_now()   # (loans and gifts change the forecasts)
        self.update_status_bar()

    def _on_repay_loan_clicked(self, player, index: int) -> None:
        result = self.operations.submit_move(player, 'repay_loan', index=index)
        if not result.get('success'):
            QMessageBox.warning(self, "Repay Loan", result.get('message', ''))
        else:
            self.add_message(result['message'])
        self._refresh_finance_now()   # (loans and gifts change the forecasts)
        self.update_status_bar()

    def DisplayAIWatchFinances(self):
        """Update AI Watch tab's finances section (all years money up/down)."""
        if not self.operations or not getattr(self, 'ai_watch_enabled', False):
            return
        if not hasattr(self, 'ai_watch_finances_down_text') or not self.ai_watch_finances_down_text:
            return
        ai_summary = self.operations.get_ai_money_debug_summary()
        down_lines = []
        up_lines = []
        for e in ai_summary.get('downs', []):
            down_lines.append(
                f"Year {e['year']}  {e['player_name']}: -${e['amount']:,}  ({e['reason']})  Balance: ${e['balance_after']:,}"
            )
        for e in ai_summary.get('ups', []):
            up_lines.append(
                f"Year {e['year']}  {e['player_name']}: +${e['amount']:,}  ({e['reason']})  Balance: ${e['balance_after']:,}"
            )
        if not down_lines:
            down_lines.append("(No money-down entries yet.)")
        if not up_lines:
            up_lines.append("(No money-up entries yet.)")
        self.ai_watch_finances_down_text.setPlainText("\n".join(down_lines))
        if hasattr(self, 'ai_watch_finances_up_text') and self.ai_watch_finances_up_text:
            self.ai_watch_finances_up_text.setPlainText("\n".join(up_lines))

    def _fare_slider_bounds(self, step: float) -> tuple[int, int]:
        """Slider range in steps of ``step`` dollars: 2 cents (a little under the 1830 base fare) to $15.00 times the
        long-distance and speed multipliers (long and fast lines may charge that many times the year's cap)."""
        from game_presets import LONG_DISTANCE_FARE_MAX_MULTIPLIER, SPEED_FARE_MAX_MULTIPLIER
        lowest = int(round(0.02 / step))
        highest = int(round(15.0 * LONG_DISTANCE_FARE_MAX_MULTIPLIER * SPEED_FARE_MAX_MULTIPLIER / step))
        return lowest, highest

    @staticmethod
    def _slider_number_box(slider, scale: float, decimals: int, prefix: str = "", suffix: str = ""):
        """A number box kept in step with ``slider`` (whose integer value x ``scale`` is shown):
        typing a value moves the slider, moving the slider updates the box."""
        box = QDoubleSpinBox()
        box.setDecimals(decimals)
        box.setRange(slider.minimum() * scale, slider.maximum() * scale)
        box.setSingleStep(scale * max(1, slider.singleStep()))
        box.setPrefix(prefix)
        box.setSuffix(suffix)
        box.setKeyboardTracking(False)  # apply on Enter / leaving the box, not every keystroke
        box.setValue(slider.value() * scale)
        box.setMinimumWidth(80)

        def from_slider(value):
            box.blockSignals(True)
            box.setValue(value * scale)
            box.blockSignals(False)

        def from_box(value):
            target = int(round(value / scale))
            target = max(slider.minimum(), min(slider.maximum(), target))
            if target != slider.value():
                slider.setValue(target)  # the slider's own handler applies the change
            from_slider(slider.value())  # snap the box to the slider's step

        slider.valueChanged.connect(from_slider)
        box.valueChanged.connect(from_box)
        return box

    def _add_line_fare_controls(self, line, layout) -> None:
        from inflation_utils import fare_step, format_fare_display

        step = fare_step(self.operations.get_year())
        lowest, highest = self._fare_slider_bounds(step)
        current_fare = self.operations.get_line_fare(line)

        layout.addWidget(QLabel("Fare:"))
        fare_slider = QSlider(Qt.Orientation.Horizontal)
        fare_slider.setMinimum(lowest)
        fare_slider.setMaximum(highest)
        fare_slider.setValue(max(lowest, min(highest, int(round(current_fare / step)))))
        fare_slider.setSingleStep(1)
        fare_slider.setPageStep(int(round(0.10 / step)))  # 10 cents
        fare_slider.setTickPosition(QSlider.TickPosition.TicksBelow)
        fare_slider.setTickInterval(int(round(1.0 / step)))  # $1
        fare_slider.setMinimumWidth(200)

        fare_label = QLabel(format_fare_display(current_fare))
        fare_label.setMinimumWidth(48)

        def update_fare(steps, line_obj=line, label=fare_label, slider=fare_slider):
            fare = steps * step
            self.operations.submit_move(self._acting_player(), 'set_fare', line=line_obj, fare=fare)
            label.setText(format_fare_display(fare))
            self._schedule_fare_forecast()

        fare_slider.valueChanged.connect(update_fare)
        layout.addWidget(fare_slider)
        layout.addWidget(self._slider_number_box(fare_slider, step, 3 if step < 0.01 else 2, prefix="$"))
    def _add_line_profit_labels(self, line, line_name: str, player_id, layout) -> None:
        """The line's net profit this year and the highest its fare could make it, each filled in once
        worked out (_update_line_profits, which also keeps them up to date)."""
        net_label, best_label = QLabel("Net profit this year: working it out…"), QLabel("")
        for label in (net_label, best_label):
            label.setStyleSheet("font-weight: normal;")
            label.setTextFormat(Qt.TextFormat.RichText)
            layout.addWidget(label)
        speed = self._line_ride_speed_text(line)
        if speed:
            speed_label = QLabel(speed)
            speed_label.setStyleSheet("font-weight: normal;")
            layout.addWidget(speed_label)
        self.player_tabs_dict[player_id].setdefault('line_profit_labels', {})[line_name] = (net_label, best_label)
        if getattr(self, '_line_profit_timer', None) is None:
            self._line_profit_timer = timer = QTimer(self)
            timer.setInterval(500)
            timer.timeout.connect(self._update_line_profits)
            timer.start()

    def _stop_best_fares(self):
        """Tell the thread working out the highest possible profits, if any, to stop; returns it."""
        worker = getattr(self, '_best_fare_thread', None)
        if worker is not None:
            worker.stopped = True
        return worker

    def _update_line_profits(self) -> None:
        """Fill in the net and highest possible profit of the lines on screen in the Lines tab, working
        out on background threads what the game does not know yet. The highest profits wait until
        the other companies have finished their turns (they would slow those down)."""
        ops = self.operations
        if not ops:
            return
        busy = self._ai_turns_running()
        if busy:
            self._stop_best_fares()
        for player_id, tabs in list((self.player_tabs_dict or {}).items()):
            shown = {}
            for name, labels in (tabs.get('line_profit_labels') or {}).items():
                try:
                    if labels[0].isVisible() and not labels[0].visibleRegion().isEmpty():
                        shown[name] = labels
                except RuntimeError:   # (its section was made again)
                    continue
            if not shown:
                continue
            player = next((p for p in ops.get_players() if ops.get_player_id(p) == player_id), None)
            if player is None:
                continue
            player = ops.get_effective_player(player) or player
            signature = ops._line_service_signature()
            state = (ops.get_year(), signature, busy)
            if tabs.get('line_profit_state') != state:
                if not self._finance_forecasts_ready():
                    for net_label, best_label in shown.values():
                        self._set_label(net_label, "Net profit this year: working it out…", "")
                        self._set_label(best_label, "", "")
                    return   # (the next tick looks again)
                try:
                    entries = (ops.forecast_player_lines(player, 1) or {}).get('lines') or []
                except Exception:
                    logger.exception("The lines' net profits could not be worked out")
                    entries = []
                tabs['line_profits'] = {e['name']: e for e in entries}
                tabs['line_profit_state'] = state
            worker = getattr(self, '_best_fare_thread', None)
            running = worker is not None and worker.isRunning()
            failed = worker.failed if worker is not None and worker.state == state[:2] else ()
            lines = ops.get_map_lines() or {}
            wanted = []
            for name, (net_label, best_label) in shown.items():
                line = lines.get(name)
                if line is None:
                    continue
                best = ops.line_best_fare_known(name, signature)
                earns = bool(ops.get_line_vehicles(line)) and len(ops.get_line_stations(line) or []) >= 2
                if best is None and earns and name not in failed:
                    wanted.append(name)
                self._show_line_profit(net_label, (tabs.get('line_profits') or {}).get(name))
                self._show_best_fare(best_label, line, best, earns, busy, name in failed)
            if running and worker.state != state[:2]:
                worker.stopped = True    # (something changed: what it works out is out of date)
            elif wanted and not running and not busy:
                self._best_fare_thread = worker = BestFareThread(ops, player, wanted, state[:2])
                worker.start()
            return

    @staticmethod
    def _set_label(label, text: str, tip: str) -> None:
        if label.text() != text:
            label.setText(text)
        if label.toolTip() != tip:
            label.setToolTip(tip)

    @staticmethod
    def _signed_money(amount) -> str:
        return f"{'−' if amount < 0 else ''}${abs(int(amount)):,}"

    def _show_line_profit(self, label, entry: dict) -> None:
        if not entry:
            self._set_label(label, "Net profit this year: not known yet", "")
            return
        net, money = int(entry['net_profit']), self._signed_money
        vehicle_upkeep = f"− vehicle upkeep {money(entry['vehicle_upkeep'])}\n" if entry['vehicle_upkeep'] else ""
        self._set_label(
            label, f"Net profit this year: <b style='color:{'#1a7f37' if net >= 0 else '#c62828'}'>{money(net)}</b>",
            "Expected this year, with the line as it is now:\n"
            f"fares {money(entry['fares'])}\n− running costs {money(entry['running'])}\n"
            f"− line upkeep {money(entry['upkeep'])} (with any rent)\n{vehicle_upkeep}"
            f"− engineers' pay {money(entry['engineers'])} (one for each vehicle)\n"
            f"− maintenance workers' pay {money(entry['maintenance_pay'])}\n"
            f"= {money(net)}, before taxes.\n"
            "Maintenance workers' pay is counted at their yearly wage, though your company pays for them only when it "
            "hires them: the Finance tab does not have it.")

    def _show_best_fare(self, label, line, best: dict, earns: bool, busy: bool, failed: bool) -> None:
        from inflation_utils import format_fare_display
        title = "Highest possible profit: "
        if not earns:
            text = title + "none until the line has two stations and a vehicle"
        elif best:
            same = best['profit'] <= best['now']
            text = f"{title}<b>{self._signed_money(best['profit'])}</b> a year " + (
                "(at this fare)" if same else f"at a fare of <b>{format_fare_display(best['fare'])}</b>")
        elif failed:
            text = title + "could not be worked out"
        elif busy:
            text = title + "once the other companies have finished their turns"
        else:
            text = title + "working it out…"
        accepted = self._line_accepted_fare_text(line)
        self._set_label(label, text, (
            "The most this line can make this year by changing only its fare: the game tries fares, works out "
            "all riders with each, and takes off the same costs as in the net profit. To earn more than this, change "
            "its timetable, vehicles or stations.\n\n" + (accepted + ".\n" if accepted else "") +
            "Above that fare riders leave the line: none are left at one and a half times it. "
            "Longer lines, faster vehicles and better quality raise it."))

    def _line_ride_speed_text(self, line) -> str:
        """'Trains run at 12 mph with this line's stops…', on a line its stops or streets slow."""
        try:
            average = self.operations.line_ride_speed(line)
            if not average or line.running_pace()[:2] == STEADY_PACE[:2]:
                return ""
            return (f"Trains run at {average * line.stop_speed_factor():.0f} mph with this line's stops"
                    f"{' and street-level track' if line.street_level_share() > 0 else ''} "
                    f"(their average speed: {average:.0f} mph)")
        except Exception:
            return ""

    def _line_accepted_fare_text(self, line) -> str:
        """'Riders accept up to $X (base $B × distance d × speed s × quality q)', for a tooltip."""
        from inflation_utils import format_fare_display
        ops = self.operations
        try:
            if hasattr(line, 'update_quality'):
                line.update_quality()
            _, base = ops.get_nominal_fare_cap()
            m = ops.get_line_fare_multipliers(line)
            low, cap = (format_fare_display(x) for x in ops.get_line_fare_range(line))
            speeds = [f"{m[k]:.2f}" for k in ('speed_low', 'speed_high')]
        except Exception:
            return ""
        return (f"Riders accept up to {cap if low == cap else f'{low}–{cap}'} "
                f"(base {format_fare_display(base)} × distance {m['distance']:.2f} "
                f"× speed {'–'.join(dict.fromkeys(speeds))} "
                f"× quality {m['quality']:.2f})")
    
    def DisplayLinesControls(self, player=None):
        if player is None:
            player = self.operations.get_current_player(self.current_player_index)
        if player is None:
            return
        player_id = self.operations.get_player_id(player)
        if player_id not in self.player_tabs_dict:
            return
        data_player = self.operations.get_effective_player(player) or player
        lines_layout = self.player_tabs_dict[player_id].get('lines_layout')
        lines_scroll_layout = self.player_tabs_dict[player_id].get('lines_scroll_layout')
        if lines_layout is None or lines_scroll_layout is None:
            return
        try:
            _ = lines_layout.count()
            _ = lines_scroll_layout.count()
        except RuntimeError:
            return
        self._clear_layout_widgets(lines_scroll_layout)
        self.player_tabs_dict[player_id]['line_profit_labels'] = {}
        self.player_tabs_dict[player_id]['line_sections'] = {}   # (filled again below, with the contents bar)
        if not any(isinstance(w, QPushButton) and w.text() == "Refresh" for i in range(lines_layout.count()) for w in [lines_layout.itemAt(i).widget()] if w):
            refresh_btn = QPushButton("Refresh")
            def refresh_with_player():
                self._refresh_assets_now('DisplayLinesControls', player)
            refresh_btn.clicked.connect(refresh_with_player)
            lines_layout.insertWidget(0, refresh_btn)
        scroll_layout = lines_scroll_layout
        
        line_names = self.operations.get_player_line_names(data_player)
        build_queue = self.operations.get_build_queue()
        player_id = self.operations.get_player_id(player)
        
        construction_line_names = set()
        for build in build_queue:
            if build.get('type') == 'line' and build.get('player'):
                if self.operations.get_effective_player(build.get('player')) == data_player:
                    line_name = build.get('data', {}).get('name')
                    if line_name:
                        construction_line_names.add(line_name)
        
        all_line_names = set(line_names) if line_names else set()
        all_line_names.update(construction_line_names)
        
        for_other = self.player_tabs_dict[player_id].get('for_other_player', False)
        if not for_other:
            from worker import MAINTENANCE_WORKER
            self._add_worker_hire_row(scroll_layout, data_player, MAINTENANCE_WORKER, note=" (keep lines in good repair)")
        if not all_line_names:
            empty_msg = "No lines owned." if for_other else "No available lines"
            scroll_layout.addWidget(QLabel(empty_msg))
        else:
            for line_name in sorted(all_line_names):
                line = self.operations.get_map_lines().get(line_name)
                is_under_construction = line_name in construction_line_names and (not line or line_name not in (line_names if line_names else []))
                
                if is_under_construction:
                    line_group = QGroupBox(f"{line_name} (Under Construction)")
                    line_group.setStyleSheet("QGroupBox { font-weight: bold; color: orange; }")
                    line_layout = QVBoxLayout()
                    line_group.setLayout(line_layout)
                    
                    build_info = None
                    for build in build_queue:
                        if build.get('type') == 'line' and build.get('player'):
                            if self.operations.get_effective_player(build.get('player')) == data_player:
                                build_line_name = build.get('data', {}).get('name')
                                if build_line_name == line_name:
                                    turns_remaining = build.get('turns_remaining')
                                    if turns_remaining is not None:
                                        line_layout.addWidget(QLabel(f"Turns remaining: {int(turns_remaining)}"))
                                    break
                    
                    scroll_layout.addWidget(line_group)
                    continue
                
                if not line:
                    continue
                
                # Other players tab: a read-only report on the line — no fare sliders or edit buttons
                if for_other:
                    import html
                    damaged_note = " — Damaged" if self.operations.is_line_damaged(line) else ""
                    line_group = QGroupBox(f"{line_name}{damaged_note}")
                    line_group.setStyleSheet("QGroupBox { font-weight: bold; }")
                    line_layout = QVBoxLayout()
                    line_group.setLayout(line_layout)
                    rows = "".join(
                        f"<tr><td style='padding-right:10px'>{html.escape(label)}</td><td>{html.escape(text)}</td></tr>"
                        for label, text in self.operations.get_line_report(line))
                    report_label = QLabel(f"<table>{rows}</table>")
                    report_label.setStyleSheet("font-weight: normal;")
                    report_label.setWordWrap(True)
                    report_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                    line_layout.addWidget(report_label)
                    scroll_layout.addWidget(line_group)
                    continue
                
                line_section = QGroupBox(line_name)
                line_section.setStyleSheet("QGroupBox { font-weight: bold; }")
                section_layout = QVBoxLayout()
                line_section.setLayout(section_layout)
                line_layout = QHBoxLayout()
                if self.operations.is_line_damaged(line):
                    damaged_label = QLabel("Damaged")
                    damaged_label.setStyleSheet("font-weight: bold; color: #d9534f;")
                    damaged_label.setToolTip("A disaster damaged this line; trains cannot cross the damaged "
                                             "stretch until its repair job in the Construction tab finishes.")
                    line_layout.addWidget(damaged_label)

                self._add_line_fare_controls(line, line_layout)
                
                frequency = self.operations.get_line_frequency(line)
                frequency_label = QLabel(f"Frequency: {frequency}/year")
                frequency_label.setMinimumWidth(120)
                line_layout.addWidget(frequency_label)
                line_layout.addWidget(QLabel("Maintenance:"))
                maint_spin = QSpinBox()
                assigned_here = int(getattr(line, 'maintenance_workers', 0) or 0)
                maint_spin.setRange(0, assigned_here + self.operations.player_maintenance_workers_free(data_player))
                maint_spin.setValue(assigned_here)
                maint_spin.setToolTip(
                    "Maintenance workers on this line, spread evenly over its stations. At a hub they also work for your other lines there. They raise line quality, each a little less than the last "
                    "(about +0.27 for the first, +1.0 for 5, +1.5 for 10, +1.9 for 20, never past 3.0), which draws more riders. Rent maintenance workers in the Workers tab."
                )

                def make_maint_handler(name, p, spin):
                    def on_change(value):
                        result = self.operations.submit_move(p, 'set_line_maintenance_workers', line_name=name, count=value)
                        if not result.get('success'):
                            QMessageBox.warning(self, "Maintenance Workers", result.get('message', ''))
                        QTimer.singleShot(0, lambda: self.DisplayLinesControls(player))
                    return on_change
                maint_spin.valueChanged.connect(make_maint_handler(line_name, data_player, maint_spin))
                line_layout.addWidget(maint_spin)
                if line.hub_workers:
                    hub_label = QLabel(f"+{line.hub_workers:.1f} at hubs")
                    hub_label.setToolTip("Maintenance workers of your other lines at the stations this line shares with them.")
                    line_layout.addWidget(hub_label)
                if not for_other and self.operations.get_available_line_upgrades(line):
                    upgrade_btn = QPushButton("Upgrade")
                    def make_upgrade_handler(l, p):
                        return lambda: self.on_upgrade_line_for_line(l, p)
                    upgrade_btn.clicked.connect(make_upgrade_handler(line, data_player))
                    line_layout.addWidget(upgrade_btn)
                line_layout.addStretch()
                section_layout.addLayout(line_layout)
                profit_layout = QHBoxLayout()
                profit_layout.setSpacing(24)
                self._add_line_profit_labels(line, line_name, player_id, profit_layout)
                profit_layout.addStretch()
                section_layout.addLayout(profit_layout)
                # (Formerly the Edit Line dialog: timetable, name, Extend on Map.)
                section_layout.addWidget(self._line_details_panel(line, line_name, data_player, editable=True))
                self.player_tabs_dict[player_id].setdefault('line_sections', {})[line_name] = line_section
                scroll_layout.addWidget(line_section)
        self._rebuild_lines_toc(player_id)
        
    
    def DisplayRollingStockInfo(self, player=None):
        if player is None:
            player = self.operations.get_current_player(self.current_player_index)
        if player is None:
            return
        player_id = self.operations.get_player_id(player)
        if player_id not in self.player_tabs_dict:
            return
        data_player = self.operations.get_effective_player(player) or player
        try:
            rolling_stock_trainsets_layout = self.player_tabs_dict[player_id]['rolling_stock_trainsets_layout']
            rolling_stock_locomotives_layout = self.player_tabs_dict[player_id]['rolling_stock_locomotives_layout']
            rolling_stock_railcars_layout = self.player_tabs_dict[player_id]['rolling_stock_railcars_layout']
        except RuntimeError:
            return
        if not rolling_stock_trainsets_layout:
            return
        try:
            self._display_rolling_stock_impl(data_player, rolling_stock_trainsets_layout, rolling_stock_locomotives_layout, rolling_stock_railcars_layout, player_id)
        except RuntimeError:
            return

    def DisplayRailcarsInfo(self, player=None):
        """Refresh only the railcars list (faster than full rolling stock rebuild)."""
        if player is None:
            player = self.operations.get_current_player(self.current_player_index)
        if player is None:
            return
        player_id = self.operations.get_player_id(player)
        if player_id not in self.player_tabs_dict:
            return
        data_player = self.operations.get_effective_player(player) or player
        player_tabs_dict = self.player_tabs_dict[player_id]
        inner_layout = player_tabs_dict.get('railcars_inner_layout')
        if inner_layout is None:
            self.DisplayRollingStockInfo(player)
            return
        try:
            self._populate_railcars_layout(inner_layout, data_player)
            self._rebuild_rolling_stock_toc(player_id)
        except RuntimeError:
            return

    @staticmethod
    def _rolling_stock_model_header(text: str) -> QLabel:
        """A model's subsection heading in the Rolling Stock tab."""
        header = QLabel(text)
        header.setStyleSheet("font-weight: bold; color: #444; margin-top: 4px;")
        return header

    def _rebuild_rolling_stock_toc(self, player_id) -> None:
        """The Rolling Stock tab's contents bar: a button per section and, indented under it, per
        model, each scrolling to its heading."""
        d = self.player_tabs_dict.get(player_id) or {}
        toc = d.get('rolling_stock_toc_layout')
        if toc is None:
            return
        try:
            self._clear_layout_widgets(toc)
            while toc.count():
                toc.takeAt(0)
        except RuntimeError:
            return
        entries = list(d.get('rolling_stock_toc_entries') or [])
        cars, car_entries = d.get('rolling_stock_railcar_toc') or (0, [])
        headers = d.get('rolling_stock_section_headers') or {}
        entries.append((f"Spare railcars ({cars})", 0, headers.get("Spare railcars (not in a trainset)")))
        entries += list(car_entries)
        for text, level, widget in entries:
            if widget is None:
                continue
            try:
                widget.isVisible()
            except RuntimeError:
                continue   # (its section was rebuilt)
            btn = QPushButton(("    " if level else "") + text)
            btn.setFlat(True)
            btn.setStyleSheet("text-align: left; padding: 1px 4px;" + ("" if level else " font-weight: bold;"))
            btn.setToolTip(f"Scroll to {text}")
            btn.clicked.connect(lambda _=False, w=widget, pid=player_id: self._scroll_to_rolling_stock(pid, w))
            toc.addWidget(btn)

    def _scroll_to_rolling_stock(self, player_id, widget) -> None:
        scroll = (self.player_tabs_dict.get(player_id) or {}).get('rolling_stock_scroll')
        if scroll is None or widget is None:
            return
        try:
            _scroll_to(scroll, widget)
        except RuntimeError:
            pass

    def _clear_layout_widgets(self, layout):
        while layout.count():
            child = layout.takeAt(0)
            widget = child.widget()
            if widget:
                # Hidden now: deleteLater only runs once control returns to the event loop, and
                # until then the old widget would still be drawn under its replacement.
                widget.hide()
                widget.deleteLater()

    def _populate_railcars_layout(self, railcars_layout, player):
        """The spare railcars, one subsection per model. Their contents bar entries are kept in
        the player's tab dict ('rolling_stock_railcar_toc') for _rebuild_rolling_stock_toc."""
        self._clear_layout_widgets(railcars_layout)
        railcars = sorted(getattr(player, 'railcars', []) or [], key=lambda c: str(getattr(c, 'name', '')))
        toc = []
        try:
            pid = self.operations.get_player_id(player)
        except Exception:
            pid = None
        d = self.player_tabs_dict.get(pid) if isinstance(getattr(self, 'player_tabs_dict', None), dict) else None
        if railcars:
            for i, car in enumerate(railcars):
                car_name = getattr(car, 'name', f'Railcar {i+1}')
                if i == 0 or getattr(railcars[i - 1], 'name', None) != getattr(car, 'name', None):
                    count = sum(1 for c in railcars if getattr(c, 'name', None) == getattr(car, 'name', None))
                    header = self._rolling_stock_model_header(f"{car_name}: {count}")
                    railcars_layout.addWidget(header)
                    toc.append((f"{car_name} ({count})", 1, header))
                cap = getattr(car, 'capacity', 0)
                railcar_layout = QHBoxLayout()
                railcar_layout.addWidget(QLabel(f"  {car_name} (Capacity: {cap})"))
                assign_btn = QPushButton("Assign to Trainset")
                def make_assign_handler(c, p):
                    return lambda: self.on_assign_railcar_to_trainset(c, p)
                assign_btn.clicked.connect(make_assign_handler(car, player))
                railcar_layout.addWidget(assign_btn)
                sell_btn = QPushButton("Sell")
                def make_sell_handler(c, p):
                    return lambda: self.on_sell_railcar_from_rolling_stock(c, p)
                sell_btn.clicked.connect(make_sell_handler(car, player))
                railcar_layout.addWidget(sell_btn)
                railcar_layout.addStretch()
                railcar_widget = QWidget()
                railcar_widget.setLayout(railcar_layout)
                railcars_layout.addWidget(railcar_widget)
        else:
            railcars_layout.addWidget(QLabel("  No spare railcars"))
        if isinstance(d, dict):
            d['rolling_stock_railcar_toc'] = (len(railcars), toc)

    def _display_rolling_stock_impl(self, player, rolling_stock_trainsets_layout, rolling_stock_locomotives_layout, rolling_stock_railcars_layout, player_id=None):
        """Implementation of DisplayRollingStockInfo - separated for try/except scope."""
        player_tabs_dict = self.player_tabs_dict.get(player_id, {}) if player_id is not None else {}
        trainsets_content_layout = player_tabs_dict.get('rolling_stock_trainsets_content_layout')
        locomotives_content_layout = player_tabs_dict.get('rolling_stock_locomotives_content_layout')
        railcars_content_layout = player_tabs_dict.get('rolling_stock_railcars_content_layout') or player_tabs_dict.get('railcars_inner_layout')
        if trainsets_content_layout is None or locomotives_content_layout is None or railcars_content_layout is None:
            return
        self._clear_layout_widgets(trainsets_content_layout)
        self._clear_layout_widgets(locomotives_content_layout)
        self._clear_layout_widgets(railcars_content_layout)
        if player_id is not None:
            self.player_tabs_dict[player_id]['railcars_inner_layout'] = railcars_content_layout
        
        trainsets_layout = trainsets_content_layout
        locomotives_layout = locomotives_content_layout
        railcars_layout = railcars_content_layout
        
        if not player_tabs_dict.get('for_other_player', False):
            from worker import ENGINEER
            engineers = self.operations.get_player_engineer_count(player)
            assigned = self.operations.get_player_assigned_trainsets_count(player)
            self._add_worker_hire_row(
                trainsets_content_layout, player, ENGINEER,
                note=f" ({assigned} running trainsets, {engineers - assigned} free)",
            )
        trainsets_section = QVBoxLayout()
        trainsets = self.operations.get_player_trainsets(player)
        # Contents bar entries: (text, level, widget to scroll to); level 0 a section, 1 a model.
        headers = player_tabs_dict.get('rolling_stock_section_headers') or {}
        toc = [("Trainsets", 0, headers.get("Trainsets"))]
        if trainsets:
            # One subsection per model (by name); in each, unassigned trainsets first, then those
            # on a line (each keeps its number).
            def _on_a_line(item):
                try:
                    return bool(self.operations.get_trainset_line_assignment(item[1]))
                except Exception:
                    return True

            def _model(ts):
                try:
                    return str(self.operations.get_trainset_locomotive_name(ts) or "Trainset")
                except Exception:
                    return "Trainset"
            by_model = {}
            for i, ts in enumerate(trainsets):
                by_model.setdefault(_model(ts), []).append((i, ts))
            ordered = []
            for model in sorted(by_model):
                items = sorted(by_model[model], key=lambda item: (_on_a_line(item), item[0]))
                running = sum(1 for item in items if _on_a_line(item))
                header = self._rolling_stock_model_header(
                    f"{model}: {len(items)} ({running} on lines, {len(items) - running} spare)")
                trainsets_section.addWidget(header)
                toc.append((f"{model} ({len(items)})", 1, header))
                ordered += items
            for i, ts in ordered:
                try:
                    loco_name = self.operations.get_trainset_locomotive_name(ts)
                    cars = len(self.operations.get_trainset_cars(ts))
                    cap = self.operations.get_trainset_capacity(ts)
                    line_assignment = self.operations.get_trainset_line_assignment(ts)
                    in_workshop = self.operations.trainset_in_maintenance(ts)
                    if in_workshop:
                        back = (f"returns to {line_assignment} at the year end" if line_assignment
                                else "a spare from the year end")
                        assignment_text = f" (Temporarily unassigned: in the workshop, {back})"
                    else:
                        assignment_text = f" (Assigned to: {line_assignment})" if line_assignment else " (Unassigned)"
                    trainset_layout = QHBoxLayout()
                    unit = not getattr(getattr(ts, 'locomotive', None), 'can_have_railcars', True)
                    cars_text = "self-contained unit" if unit else f"{cars} cars"
                    trainset_label = QLabel(f"  Trainset {i+1}: {loco_name}, {cars_text}, Capacity: {cap}{assignment_text}")
                    trainset_layout.addWidget(trainset_label)
                    if in_workshop:
                        pass   # (cannot be moved while in the workshop)
                    elif line_assignment:
                        unassign_btn = QPushButton("Unassign")
                        def make_unassign_handler(t, p):
                            return lambda: self.on_unassign_trainset_for_trainset(t, p)
                        unassign_btn.clicked.connect(make_unassign_handler(ts, player))
                        trainset_layout.addWidget(unassign_btn)
                        trainset_layout.addWidget(self._assign_to_line_button(ts, player, 'assign_trainset', line_assignment))
                    else:
                        trainset_layout.addWidget(self._assign_to_line_button(ts, player, 'assign_trainset'))
                    for menu_btn in self._trainset_menu_buttons(ts, player):
                        trainset_layout.addWidget(menu_btn)
                    sell_btn = QPushButton("Sell")
                    def make_sell_handler(t, p):
                        return lambda: self.on_sell_trainset_from_rolling_stock(t, p)
                    sell_btn.clicked.connect(make_sell_handler(ts, player))
                    trainset_layout.addWidget(sell_btn)
                    trainset_layout.addStretch()
                    trainset_widget = QWidget()
                    trainset_widget.setLayout(trainset_layout)
                    trainsets_section.addWidget(trainset_widget)
                except Exception:
                    trainsets_section.addWidget(QLabel(f"  Trainset {i+1}: [Error loading]"))
        else:
            trainsets_section.addWidget(QLabel("  No trainsets"))
        # Workshop: the trains being repaired this year.
        try:
            in_workshop_list = self.operations.player_trainsets_in_workshop(player)
        except Exception:
            in_workshop_list = []
        workshop_header = QLabel(f"Workshop: {len(in_workshop_list)} trainset(s)")
        workshop_header.setStyleSheet("font-weight: bold; font-size: 13px; margin-top: 6px;")
        trainsets_section.addWidget(workshop_header)
        toc.append((f"Workshop ({len(in_workshop_list)})", 0, workshop_header))
        if in_workshop_list:
            numbers = {id(t): n + 1 for n, t in enumerate(trainsets or [])}
            shown_models = set()
            for ts in sorted(in_workshop_list, key=lambda t: str(self.operations.get_trainset_locomotive_name(t) or "")):
                model = str(self.operations.get_trainset_locomotive_name(ts) or "Trainset")
                if model not in shown_models:
                    shown_models.add(model)
                    count = sum(1 for t in in_workshop_list
                                if str(self.operations.get_trainset_locomotive_name(t) or "Trainset") == model)
                    header = self._rolling_stock_model_header(f"{model}: {count}")
                    trainsets_section.addWidget(header)
                    toc.append((f"{model} ({count})", 1, header))
                loco_name = self.operations.get_trainset_locomotive_name(ts)
                line_assignment = self.operations.get_trainset_line_assignment(ts)
                after = (f"back on {line_assignment} at the year end (no spare could replace it)" if line_assignment
                         else "replaced on its line by a spare; a spare itself from the year end")
                trainsets_section.addWidget(QLabel(
                    f"  Trainset {numbers.get(id(ts), '?')}: {loco_name} — in for maintenance this year; {after}"))
        else:
            trainsets_section.addWidget(QLabel("  No trainsets in the workshop"))
        # Buses and ferries: the spare ones can be put on a bus or ferry line.
        try:
            spare = self.operations.get_unassigned_road_and_water_vehicles(player)
            fleet = list(getattr(player, 'buses', None) or []) + list(getattr(player, 'ferries', None) or [])
        except Exception:
            spare, fleet = [], []
        if fleet:
            header = QLabel(f"Buses and ferries: {len(fleet)} ({len(spare)} spare)")
            header.setStyleSheet("font-weight: bold; font-size: 13px; margin-top: 6px;")
            trainsets_section.addWidget(header)
            toc.append((f"Buses and ferries ({len(fleet)})", 0, header))
            # One row per kind of vehicle and the line it runs on (identical buses grouped),
            # the ones on lines first.
            from vehicle import Bus as _BusVehicle
            where = {}
            for line_name, line in (self.operations.get_map_lines() or {}).items():
                for v in (getattr(line, 'vehicles', None) or []):
                    where[id(v)] = line_name
            groups = {}
            for v in fleet:
                kind = "Bus" if isinstance(v, _BusVehicle) else "Ferry"
                key = (kind, getattr(v, 'name', kind), where.get(id(v)))
                groups.setdefault(key, []).append(v)
            model_count = {}
            for (kind, name, _line_name), vehicles in groups.items():
                model_count[(kind, name)] = model_count.get((kind, name), 0) + len(vehicles)
            shown_models = set()
            # By model (buses, then ferries), and in each the ones on lines first.
            for (kind, name, line_name), vehicles in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2] is None, kv[0][2] or '')):
                if (kind, name) not in shown_models:
                    shown_models.add((kind, name))
                    model_header = self._rolling_stock_model_header(f"{kind}: {name}: {model_count[(kind, name)]}")
                    trainsets_section.addWidget(model_header)
                    toc.append((f"{name} ({model_count[(kind, name)]})", 1, model_header))
                cap = int(getattr(vehicles[0], 'capacity', 0) or 0)
                count = f" × {len(vehicles)}" if len(vehicles) > 1 else ""
                state = f"on {line_name}" if line_name else "spare"
                row = QHBoxLayout()
                row.addWidget(QLabel(f"  {kind}: {name}{count} — {state} ({cap} seats each)"))
                if line_name:
                    off_btn = QPushButton("Take One Off")
                    off_btn.setToolTip(f"Take one {name} off {line_name} (it becomes a spare and frees its engineer).")

                    def make_off_handler(v, p):
                        def take_off():
                            try:
                                self.operations.submit_move(p, 'unassign_vehicle', vehicle=v)
                                self.add_message(f"{getattr(v, 'name', 'Vehicle')} taken off its line.")
                            except Exception as e:
                                QMessageBox.warning(self, "Take Off Line", str(e))
                            self.refresh_all_displays()
                            self._refresh_assets_now('DisplayRollingStockInfo', player)
                        return take_off
                    off_btn.clicked.connect(make_off_handler(vehicles[-1], player))
                    row.addWidget(off_btn)
                else:
                    row.addWidget(self._assign_to_line_button(vehicles[-1], player, 'assign_vehicle'))
                    sell_btn = QPushButton("Sell One")
                    sell_btn.setToolTip(f"Sell one spare {name} for half its price.")
                    sell_btn.clicked.connect(
                        lambda _checked=False, v=vehicles[-1], p=player: self.on_sell_spare_road_water_vehicle(v, p))
                    row.addWidget(sell_btn)
                row.addStretch()
                holder = QWidget()
                holder.setLayout(row)
                trainsets_section.addWidget(holder)
        
        trainsets_w = QWidget()
        trainsets_w.setLayout(trainsets_section)
        trainsets_layout.addWidget(trainsets_w)
        
        locomotives_section = QVBoxLayout()
        locomotives = getattr(player, 'locomotives', [])
        regular_locomotives = []
        self_contained_locomotives = []
        for loco in locomotives:
            if _locomotive_is_self_contained(loco):
                self_contained_locomotives.append(loco)
            else:
                regular_locomotives.append(loco)
        if self_contained_locomotives:
            for i, loco in enumerate(self_contained_locomotives):
                loco_name = getattr(loco, 'name', f'Unit {i+1}')
                loco_layout = QHBoxLayout()
                loco_label = QLabel(f"  {loco_name} (self-contained unit, from an older save)")
                loco_layout.addWidget(loco_label)
                create_ts_btn = QPushButton("Create Trainset")
                def make_create_handler(l, p):
                    return lambda: self.on_create_trainset_from_locomotive(l, p)
                create_ts_btn.clicked.connect(make_create_handler(loco, player))
                loco_layout.addWidget(create_ts_btn)
                sell_btn = QPushButton("Sell")
                def make_sell_handler(l, p):
                    return lambda: self.on_sell_locomotive_from_rolling_stock(l, p)
                sell_btn.clicked.connect(make_sell_handler(loco, player))
                loco_layout.addWidget(sell_btn)
                loco_layout.addStretch()
                loco_widget = QWidget()
                loco_widget.setLayout(loco_layout)
                trainsets_section.addWidget(loco_widget)
        toc.append((f"Spare locomotives ({len(locomotives)})", 0,
                    headers.get("Spare locomotives (not in a trainset)")))
        if regular_locomotives:
            regular_locomotives = sorted(regular_locomotives, key=lambda l: str(getattr(l, 'name', '')))
            for i, loco in enumerate(regular_locomotives):
                loco_name = getattr(loco, 'name', f'Locomotive {i+1}')
                if i == 0 or getattr(regular_locomotives[i - 1], 'name', None) != getattr(loco, 'name', None):
                    count = sum(1 for l in regular_locomotives if getattr(l, 'name', None) == getattr(loco, 'name', None))
                    header = self._rolling_stock_model_header(f"{loco_name}: {count}")
                    locomotives_section.addWidget(header)
                    toc.append((f"{loco_name} ({count})", 1, header))
                loco_layout = QHBoxLayout()
                loco_label = QLabel(f"  {loco_name}")
                loco_layout.addWidget(loco_label)
                create_ts_btn = QPushButton("Create Trainset")
                def make_create_handler(l, p):
                    return lambda: self.on_create_trainset_from_locomotive(l, p)
                create_ts_btn.clicked.connect(make_create_handler(loco, player))
                loco_layout.addWidget(create_ts_btn)
                sell_btn = QPushButton("Sell")
                def make_sell_handler(l, p):
                    return lambda: self.on_sell_locomotive_from_rolling_stock(l, p)
                sell_btn.clicked.connect(make_sell_handler(loco, player))
                loco_layout.addWidget(sell_btn)
                loco_layout.addStretch()
                loco_widget = QWidget()
                loco_widget.setLayout(loco_layout)
                locomotives_section.addWidget(loco_widget)
        elif not self_contained_locomotives:
            locomotives_section.addWidget(QLabel("  No spare locomotives"))

        locomotives_w = QWidget()
        locomotives_w.setLayout(locomotives_section)
        locomotives_layout.addWidget(locomotives_w)
        
        self._populate_railcars_layout(railcars_layout, player)
        if player_id is not None:
            self.player_tabs_dict[player_id]['rolling_stock_toc_entries'] = toc
            self._rebuild_rolling_stock_toc(player_id)
    
    def DisplayWorkersControls(self, player=None):
        if player is None:
            player = self.operations.get_current_player(self.current_player_index)
        if player is None:
            return
        player_id = self.operations.get_player_id(player)
        if player_id not in self.player_tabs_dict:
            return
        data_player = self.operations.get_effective_player(player) or player
        workers_layout = self.player_tabs_dict[player_id]['workers_layout']
        workers_scroll_layout = self.player_tabs_dict[player_id].get('workers_scroll_layout')
        if not workers_layout or workers_scroll_layout is None:
            return
        try:
            _ = workers_layout.count()
            _ = workers_scroll_layout.count()
        except RuntimeError:
            return
        self._clear_layout_widgets(workers_scroll_layout)
        if not any(isinstance(w, QPushButton) and w.text() == "Refresh Workers Controls" for i in range(workers_layout.count()) for w in [workers_layout.itemAt(i).widget()] if w):
            refresh_btn = QPushButton("Refresh Workers Controls")
            def refresh_with_player():
                self._refresh_assets_now('DisplayWorkersControls', player)
            refresh_btn.clicked.connect(refresh_with_player)
            workers_layout.insertWidget(1, refresh_btn)
        
        scroll_layout = workers_scroll_layout
        
        from worker import ENGINEER, CONSTRUCTION_WORKER, LAWYER, MAINTENANCE_WORKER
        
        worker_section = QVBoxLayout()
        worker_label = QLabel("Worker Salaries:")
        worker_label.setStyleSheet("font-weight: bold;")
        worker_section.addWidget(worker_label)
        
        def create_worker_salary_control(worker_type, rental, p):
            if not rental:
                return None
            
            worker_count = rental.quantity
            strike_info = ""
            if rental.is_on_strike():
                strike_info = f" [ON STRIKE - {rental.strike_turns_remaining} turns remaining! Demanding {rental.demanded_multiplier:.2f}x]"
                strike_info = f"<span style='color: red; font-weight: bold;'>{strike_info}</span>"
            
            worker_layout = QHBoxLayout()
            floor = float(getattr(rental, 'demanded_multiplier', 1.0) or 1.0)
            on_strike_info = strike_info

            def label_text_for(multiplier: float) -> str:
                """The row's label at this pay: the strike warning shows only while the pay is
                below the least the workers accept (and goes as soon as it is raised enough)."""
                info = on_strike_info
                from worker import pay_below_demand
                if not info and pay_below_demand(multiplier, floor):
                    info = (f"<span style='color: #c60; font-weight: bold;'> [Strike warning: they accept no "
                            f"less than {floor:.2f}x]</span>")
                return (f"  {worker_type.name} Salary Multiplier ({worker_count} {worker_type.name.lower()}s,"
                        f" least accepted {floor:.2f}x):{info}")
            worker_label_widget = QLabel(label_text_for(rental.get_salary_multiplier()))
            worker_label_widget.setTextFormat(Qt.TextFormat.RichText)
            worker_layout.addWidget(worker_label_widget)
            
            current_multiplier = rental.get_salary_multiplier()
            
            salary_slider = QSlider(Qt.Orientation.Horizontal)
            # In hundredths, like the least accepted pay beside it: in tenths, pay of 1.05x read "1.1x"
            # next to "least accepted 1.10x", as if 1.1x were not enough.
            from worker import SALARY_MULTIPLIER_MAX, SALARY_MULTIPLIER_MIN
            salary_slider.setMinimum(int(round(SALARY_MULTIPLIER_MIN * 100)))
            salary_slider.setMaximum(int(round(SALARY_MULTIPLIER_MAX * 100)))
            salary_slider.setSingleStep(5)
            salary_slider.setPageStep(10)
            salary_slider.setValue(int(round(current_multiplier * 100)))
            salary_slider.setTickPosition(QSlider.TickPosition.TicksBelow)
            salary_slider.setTickInterval(100)
            salary_slider.setMinimumWidth(200)
            
            salary_label = QLabel(f"{current_multiplier:.2f}x")
            salary_label.setMinimumWidth(50)
            
            current_year = self.operations.get_year()
            yearly_cost = rental.get_yearly_cost(current_year)
            cost_label = QLabel(f"Yearly cost: ${fmt_money(yearly_cost)}")
            
            salary_key = (self.operations.get_player_id(p), worker_type.name)
            if not hasattr(self, 'salary_sliders'):
                self.salary_sliders = {}
            self.salary_sliders[salary_key] = (salary_slider, salary_label, worker_type)
            
            def make_salary_updater(slider, label, cost_label, worker_type_obj, rental_obj, current_year):
                # Applied once the slider settles (each change is sent to the server in network games).
                apply_timer = QTimer(slider)
                apply_timer.setSingleShot(True)
                apply_timer.setInterval(250)

                def apply_salary():
                    was_warned = rental_obj is not None and rental_obj.is_underpaid()
                    result = self.operations.submit_move(p, 'set_worker_pay', worker_type_name=worker_type_obj.name, multiplier=slider.value() / 100.0)
                    # Cut below the least they accept: the workers warn at once.
                    for warning in (result or {}).get('strike_warnings') or [] if isinstance(result, dict) else []:
                        self.add_message("Strike warning: " + warning, level='urgent')
                    # (the company's rental now: a networked game's move replaces it with the server's)
                    rental_now = (p.get_worker_rental(worker_type_obj.name) if hasattr(p, 'get_worker_rental')
                                  else None) or rental_obj
                    if rental_now:
                        cost_label.setText(f"Yearly cost: ${fmt_money(rental_now.get_yearly_cost(current_year))}")
                    if was_warned and rental_now is not None and not rental_now.is_underpaid():
                        # The warning is no longer needed: refresh the tab (after this callback,
                        # since the refresh replaces this slider).
                        QTimer.singleShot(0, lambda: self.DisplayWorkersControls(player))
                apply_timer.timeout.connect(apply_salary)

                def update_salary(value):
                    label.setText(f"{value / 100.0:.2f}x")
                    worker_label_widget.setText(label_text_for(value / 100.0))  # warning on/off at once
                    apply_timer.start()
                return update_salary
            
            salary_slider.valueChanged.connect(make_salary_updater(salary_slider, salary_label, cost_label, worker_type, rental, current_year))
            
            worker_layout.addWidget(salary_slider)
            worker_layout.addWidget(self._slider_number_box(salary_slider, 0.01, 2, suffix="x"))
            worker_layout.addWidget(cost_label)
            
            fire_btn = QPushButton(f"Fire {worker_type.name}s")
            def make_fire_handler(p, wt):
                return lambda: self.on_fire_workers_clicked(p, wt)
            fire_btn.clicked.connect(make_fire_handler(p, worker_type))
            worker_layout.addWidget(fire_btn)
            
            worker_widget = QWidget()
            worker_widget.setLayout(worker_layout)
            return worker_widget
        
        engineer_rental = self.operations.get_player_worker_rental(data_player, ENGINEER.name)
        if engineer_rental:
            engineer_widget = create_worker_salary_control(ENGINEER, engineer_rental, data_player)
            if engineer_widget:
                worker_section.addWidget(engineer_widget)
        
        construction_rental = self.operations.get_player_worker_rental(data_player, CONSTRUCTION_WORKER.name)
        if construction_rental:
            construction_widget = create_worker_salary_control(CONSTRUCTION_WORKER, construction_rental, data_player)
            if construction_widget:
                worker_section.addWidget(construction_widget)
        
        lawyer_rental = self.operations.get_player_worker_rental(data_player, LAWYER.name)
        if lawyer_rental:
            lawyer_widget = create_worker_salary_control(LAWYER, lawyer_rental, data_player)
            if lawyer_widget:
                worker_section.addWidget(lawyer_widget)
        
        maintenance_rental = self.operations.get_player_worker_rental(data_player, MAINTENANCE_WORKER.name)
        if maintenance_rental:
            maintenance_widget = create_worker_salary_control(MAINTENANCE_WORKER, maintenance_rental, data_player)
            if maintenance_widget:
                worker_section.addWidget(maintenance_widget)
        
        if not (engineer_rental or construction_rental or lawyer_rental or maintenance_rental):
            worker_section.addWidget(QLabel("  No workers rented."))
        
        worker_widget = QWidget()
        worker_widget.setLayout(worker_section)
        scroll_layout.addWidget(worker_widget)
        
        if not self.player_tabs_dict[player_id].get('for_other_player', False):
            hire_section = QVBoxLayout()
            hire_label = QLabel("Hire Workers:")
            hire_label.setStyleSheet("font-weight: bold; font-size: 14px;")
            hire_section.addWidget(hire_label)
            from worker import CONSTRUCTION_WORKER, ENGINEER, LAWYER, MAINTENANCE_WORKER
            for hire_type in (ENGINEER, CONSTRUCTION_WORKER, MAINTENANCE_WORKER, LAWYER):
                self._add_worker_hire_row(hire_section, data_player, hire_type)
            hire_widget = QWidget()
            hire_widget.setLayout(hire_section)
            scroll_layout.addWidget(hire_widget)
        
    
    def DisplayLawInfo(self, player=None):
        if player is None:
            player = self.operations.get_current_player(self.current_player_index)
        if player is None:
            return
        player_id = self.operations.get_player_id(player)
        if player_id not in self.player_tabs_dict:
            return
        law_layout = self.player_tabs_dict[player_id]['law_layout']
        if not law_layout:
            return
        try:
            _ = law_layout.count()
        except RuntimeError:
            return
        if self.operations is None:
            law_layout.addWidget(QLabel("Game has not started yet."))
            return
        while law_layout.count():
            child = law_layout.takeAt(0)
            if child.widget():
                child.widget().deleteLater()
        
        refresh_btn = QPushButton("Refresh Law Info")
        def refresh_with_player():
            self.DisplayLawInfo(player)
        refresh_btn.clicked.connect(refresh_with_player)
        law_layout.addWidget(refresh_btn)
        
        # Use effective player for content so merged humans see the same company (lawyers, lawsuits)
        display_player = self.operations.get_effective_player(player)
        
        scroll = QScrollArea()
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll_widget = QWidget()
        scroll_layout = QVBoxLayout()
        scroll_widget.setLayout(scroll_layout)
        
        try:
            
            try:
                player_section = QVBoxLayout()
                
                lawyer_count = self.operations.get_player_lawyer_count(display_player)
                available = self.operations.get_player_available_lawyer_count(display_player)
                lawyer_label = QLabel(f"  Lawyers: {lawyer_count} total, {available} available for lawsuits (rest drafting laws)")
                player_section.addWidget(lawyer_label)
                if not self.player_tabs_dict[player_id].get('for_other_player', False):
                    from worker import LAWYER
                    self._add_worker_hire_row(player_section, display_player, LAWYER)
                
                excuses = self.operations.get_player_lawsuit_excuses(display_player)
                if excuses:
                    excuses_label = QLabel(f"  Lawsuit Excuses: {len(excuses)}")
                    player_section.addWidget(excuses_label)
                    for excuse in excuses:
                        try:
                            current_year = self.operations.get_year()
                            damages = excuse.get_damages(current_year) if hasattr(excuse, 'get_damages') else excuse.base_damages
                            excuse_label = QLabel(f"    - {excuse.cause}: ${fmt_money(damages)} (${fmt_money(excuse.base_damages)} base)")
                            player_section.addWidget(excuse_label)
                        except Exception as e:
                            excuse_label = QLabel(f"    - {excuse.cause if hasattr(excuse, 'cause') else 'Unknown'}: Error displaying damages")
                            player_section.addWidget(excuse_label)
                
                # Law drafting section
                draft_options = self.operations.get_law_draft_options(display_player)
                in_progress, ready_list = self.operations.get_player_drafts(display_player)
                player_section.addWidget(QLabel("--- Law drafting (lawyers draft; occupied lawyers cannot fight lawsuits) ---"))
                if in_progress:
                    player_section.addWidget(QLabel(f"  Drafting: {len(in_progress)} law(s) in progress (ready next year)"))
                if ready_list:
                    for item in ready_list:
                        law_type = item[0]
                        lbl = next((o['label'] for o in draft_options if o['id'] == law_type), law_type)
                        row = QVBoxLayout()
                        row.addWidget(QLabel(f"  Ready: {lbl}"))
                        opts = {o['id']: o for o in draft_options}
                        req_target = opts.get(law_type, {}).get('requires_target', False)
                        target_combo = QComboBox()
                        for p in self.operations.get_active_players():
                            if p != display_player:
                                target_combo.addItem(self.operations.get_player_name(p), p)
                        draft_targets = item[3] if len(item) > 3 else None
                        if draft_targets:
                            tgt_names = ", ".join(self.operations.get_player_name(p) for p in draft_targets if p)
                            row.addWidget(QLabel(f"  Targets: {tgt_names}"))
                        if req_target:
                            row.addWidget(QLabel("Target:"))
                            row.addWidget(target_combo)
                        sub_btn = QPushButton("Submit to Committee")
                        def make_submit(p, lt, need_tgt, tgt_combo):
                            def submit():
                                target = tgt_combo.currentData() if need_tgt else None
                                r = self.operations.submit_move(p, 'submit_law', law_type=lt, target_player=target)
                                QMessageBox.information(self, "Law Submission", r['message'])
                                self.DisplayLawInfo(p)
                                self.DisplayGovernmentInfo()
                            return submit
                        sub_btn.clicked.connect(make_submit(display_player, law_type, req_target, target_combo))
                        row.addWidget(sub_btn)
                        w = QWidget()
                        w.setLayout(row)
                        player_section.addWidget(w)
                draft_row = QVBoxLayout()
                draft_top = QHBoxLayout()
                draft_combo = QComboBox()
                for o in draft_options:
                    draft_combo.addItem(o['label'], o['id'])
                lawyer_spin = QSpinBox()
                lawyer_spin.setMinimum(1)
                lawyer_spin.setMaximum(max(1, display_player.get_lawyer_count()))
                lawyer_spin.setValue(1)
                lawyer_spin.setToolTip("More lawyers = higher success chance when submitting")
                draft_top.addWidget(QLabel("Draft law:"))
                draft_top.addWidget(draft_combo)
                draft_top.addWidget(QLabel("Lawyers:"))
                draft_top.addWidget(lawyer_spin)
                draft_row.addLayout(draft_top)
                target_checks_container = QWidget()
                target_checks_layout = QHBoxLayout()
                target_label = QLabel("")
                target_checks_layout.addWidget(target_label)
                target_checkboxes = {}
                for p in self.operations.get_active_players():
                    cb = QCheckBox(self.operations.get_player_name(p))
                    cb.setChecked(p == display_player)
                    target_checkboxes[id(p)] = (p, cb)
                    target_checks_layout.addWidget(cb)
                target_checks_container.setLayout(target_checks_layout)
                from operations import HARMFUL_LAW_TYPES
                def on_law_type_changed():
                    lt = draft_combo.currentData()
                    opts = {o['id']: o for o in draft_options}
                    target_checks_container.setVisible(opts.get(lt, {}).get('allows_multi_target', False))
                    harmful = lt in HARMFUL_LAW_TYPES
                    if harmful:
                        target_label.setText("Targets (harmed by the law; every other company's seats help pass it):")
                    else:
                        target_label.setText("Beneficiaries (helped by the law; their seats help pass it):")
                    for pl, cb in target_checkboxes.values():
                        if pl == display_player:
                            cb.setVisible(not harmful)  # you never target yourself
                            cb.setChecked(not harmful)
                        elif harmful is False:
                            cb.setChecked(False)
                draft_combo.currentIndexChanged.connect(on_law_type_changed)
                on_law_type_changed()
                draft_row.addWidget(target_checks_container)
                def on_start_draft():
                    lt = draft_combo.currentData()
                    num = lawyer_spin.value()
                    opts = {o['id']: o for o in draft_options}
                    tgt_players = None
                    if opts.get(lt, {}).get('allows_multi_target', False):
                        tgt_players = [pl for pl, cb in target_checkboxes.values()
                                       if cb.isChecked() and cb.isVisibleTo(target_checks_container)]
                        if lt in HARMFUL_LAW_TYPES:
                            tgt_players = [pl for pl in tgt_players if pl != display_player]
                            if not tgt_players:
                                QMessageBox.warning(self, "Law Draft", "Select at least one target.")
                                return
                        elif not tgt_players:
                            tgt_players = [display_player]
                    r = self.operations.submit_move(display_player, 'start_law_draft', law_type=lt, num_lawyers=num, target_players=tgt_players)
                    QMessageBox.information(self, "Law Draft", r['message'])
                    self.DisplayLawInfo(player)
                start_btn = QPushButton("Start Draft (1 year)")
                start_btn.clicked.connect(on_start_draft)
                draft_row.addWidget(start_btn)
                dw = QWidget()
                dw.setLayout(draft_row)
                player_section.addWidget(dw)
                
                player_section.addWidget(QLabel("--- File lawsuit ---"))
                file_btn = QPushButton(f"File Lawsuit ({self.operations.get_player_name(display_player)})")
                def make_file_handler(p):
                    return lambda: self.on_file_lawsuit_clicked(p)
                file_btn.clicked.connect(make_file_handler(display_player))
                player_section.addWidget(file_btn)
                player_widget = QWidget()
                player_widget.setLayout(player_section)
                scroll_layout.addWidget(player_widget)
            except Exception as e:
                error_label = QLabel(f"Error displaying player {self.operations.get_player_name(player)}: {str(e)}")
                scroll_layout.addWidget(error_label)
        except Exception as e:
            scroll_layout.addWidget(QLabel(f"Error loading lawsuit info: {str(e)}"))
        
        scroll.setWidget(scroll_widget)
        scroll.setWidgetResizable(True)
        law_layout.addWidget(scroll)
    
    def on_file_lawsuit_clicked(self, plaintiff):
        excuses = self.operations.get_player_lawsuit_excuses(plaintiff)
        current_year = self.operations.get_year()
        
        
        dlg = QDialog(self)
        dlg.setWindowTitle("File Lawsuit")
        dlg.setGeometry(200, 200, 500, 400)
        layout = QVBoxLayout()
        
        layout.addWidget(QLabel("Select excuse (or make one up):"))
        excuse_combo = QComboBox()
        excuse_combo.addItem("Make up a cause (10% base chance)", None)
        for excuse in excuses:
            damages = excuse.get_damages(current_year)
            excuse_combo.addItem(f"{excuse.cause} (${fmt_money(damages)})", excuse)
        layout.addWidget(excuse_combo)
        
        
        made_up_cause_input = QLineEdit()
        made_up_cause_input.setPlaceholderText("Enter your made-up cause (e.g., 'Unfair Competition')")
        made_up_cause_input.setEnabled(False)  
        layout.addWidget(QLabel("Made-up cause:"))
        layout.addWidget(made_up_cause_input)
        
        def on_excuse_changed(index):
            selected_excuse = excuse_combo.itemData(index)
            
            made_up_cause_input.setEnabled(index == 0)
            if index != 0:
                made_up_cause_input.clear()
        
        excuse_combo.currentIndexChanged.connect(on_excuse_changed)
        
        on_excuse_changed(0)  
        
        layout.addWidget(QLabel("Select defendant:"))
        defendant_combo = QComboBox()
        active_players = self.operations.get_active_players()
        for player in active_players:
            if player != plaintiff:
                defendant_combo.addItem(self.operations.get_player_name(player), player)
        layout.addWidget(defendant_combo)
        
        if defendant_combo.count() == 0:
            QMessageBox.information(self, "No Defendants", "No other players available to sue.")
            dlg.close()
            return
        
        btn_layout = QHBoxLayout()
        file_btn = QPushButton("File Lawsuit")
        cancel_btn = QPushButton("Cancel")
        btn_layout.addWidget(file_btn)
        btn_layout.addWidget(cancel_btn)
        layout.addLayout(btn_layout)
        
        dlg.setLayout(layout)
        
        def do_file():
            selected_excuse = excuse_combo.currentData()
            defendant = defendant_combo.currentData()

            is_made_up = excuse_combo.currentIndex() == 0
            made_up_cause = made_up_cause_input.text().strip() if is_made_up else ""

            if not defendant:
                QMessageBox.warning(dlg, "Error", "Please select a defendant.")
                return

            if is_made_up and not made_up_cause:
                QMessageBox.warning(dlg, "Error", "Please enter a made-up cause or select an excuse.")
                return

            result = self.operations.submit_move(plaintiff, 'file_lawsuit', defendant=defendant, excuse=selected_excuse, made_up_cause=made_up_cause)
            if not result.get('success'):
                QMessageBox.warning(dlg, "Error", result.get('message', 'Unknown error.'))
                return
            # Damages, reparations and court costs are paid at once: show both companies' new money.
            self.update_status_bar()

            r = result
            QMessageBox.warning(
                self,
                f"You've been sued by {r['plaintiff_name']}!",
                f"{r['defendant_name']}, you have been sued by {r['plaintiff_name']}!\n\n"
                f"Cause: {r['cause']}\n"
                f"Damages sought: ${fmt_money(r['damages'])}\n\n"
                f"Your lawyers: {r['defendant_lawyers']}\n"
                f"{r['plaintiff_name']}'s lawyers: {r['plaintiff_lawyers']}"
            )
            QMessageBox.information(self, "Lawsuit Result", r['result_message'])
            dlg.close()

            for company in (plaintiff, defendant):
                if company is not None and not getattr(company, 'is_ai', False):
                    self.DisplayLawInfo(company)
                    self.DisplayLinesControls(company)
                    self.DisplayWorkersControls(company)
            self.DisplayMarketplaceInfo()
            self.update_status_bar()

        file_btn.clicked.connect(do_file)
        cancel_btn.clicked.connect(dlg.close)
        dlg.exec()

    def on_government_lobby_clicked(self, player):
        """Open lobby dialog for government seats only (influence_seat, influence_tiebreaker)."""
        self._open_lobby_dialog(player, self.operations.get_government_lobby_options(player))

    def on_lobby_clicked(self, player):
        """Open full lobby dialog (all options). Kept for any remaining uses."""
        self._open_lobby_dialog(player, self.operations.get_lobby_options(player))

    def _open_lobby_dialog(self, player, options):
        """Open lobby dialog with given options. Used for government (seats) and legacy full lobby."""
        if not options:
            QMessageBox.information(self, "Lobby", "No lobby options available.")
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Lobby Government")
        dlg.setGeometry(200, 200, 500, 280)
        layout = QVBoxLayout()
        layout.addWidget(QLabel("Pay money to influence the government. The more you pay, the more likely it is to succeed."))

        layout.addWidget(QLabel("What do you want to lobby for?"))
        option_combo = QComboBox()
        for o in options:
            option_combo.addItem(o['label'], o)
        layout.addWidget(option_combo)

        target_combo = QComboBox()
        target_label = QLabel("Target player:")
        layout.addWidget(target_label)
        layout.addWidget(target_combo)
        target_checks_widget = QWidget()
        target_checks_layout = QHBoxLayout()
        target_checks_layout.addWidget(QLabel("Target(s):"))
        target_checkboxes = {}
        others = [p for p in self.operations.get_active_players() if p != player]
        for p in others:
            target_combo.addItem(self.operations.get_player_name(p), p)
            cb = QCheckBox(self.operations.get_player_name(p))
            target_checkboxes[id(p)] = (p, cb)
            target_checks_layout.addWidget(cb)
        target_checks_widget.setLayout(target_checks_layout)
        layout.addWidget(target_checks_widget)
        def toggle_target(ix):
            o = option_combo.itemData(ix)
            need = o and o.get('requires_target')
            multi = o and o.get('allows_multi_target', False)
            target_label.setVisible(need and not multi)
            target_combo.setVisible(need and not multi)
            target_checks_widget.setVisible(need and multi)
        option_combo.currentIndexChanged.connect(toggle_target)
        toggle_target(0)

        amount_layout = QHBoxLayout()
        amount_layout.addWidget(QLabel("Amount ($):"))
        amount_spin = QSpinBox()
        amount_spin.setRange(self.operations.get_lobby_minimum_cost(), 100_000_000)
        amount_spin.setSingleStep(max(100, self.operations.get_lobby_default_amount('influence_seat') // 10))
        # (Starts at the option's lobby cost, the high chance; changes with the option chosen.)
        def default_amount_for_option(_ix=None):
            o = option_combo.currentData()
            amount_spin.setValue(self.operations.get_lobby_default_amount(o['id'] if o else 'drop_excuse'))
        default_amount_for_option()
        option_combo.currentIndexChanged.connect(default_amount_for_option)
        amount_spin.setPrefix("$ ")
        amount_spin.setGroupSeparatorShown(True)
        amount_layout.addWidget(amount_spin)
        layout.addLayout(amount_layout)

        chance_label = QLabel()
        def update_chance():
            amt = amount_spin.value()
            o = option_combo.currentData()
            opt_id = o['id'] if o else 'drop_excuse'
            chance = self.operations.get_lobby_success_chance(amt, opt_id)
            chance_label.setText(f"Estimated success chance: {chance * 100:.0f}%")
        amount_spin.valueChanged.connect(update_chance)
        option_combo.currentIndexChanged.connect(update_chance)
        update_chance()
        layout.addWidget(chance_label)

        money = self.operations.get_player_money(player)
        layout.addWidget(QLabel(f"Your money: ${fmt_money(money)}"))

        btn_layout = QHBoxLayout()
        ok_btn = QPushButton("Lobby")
        cancel_btn = QPushButton("Cancel")
        btn_layout.addWidget(ok_btn)
        btn_layout.addWidget(cancel_btn)
        layout.addLayout(btn_layout)
        dlg.setLayout(layout)

        def do_lobby():
            amt = amount_spin.value()
            o = option_combo.currentData()
            option_id = o['id'] if o else 'drop_excuse'
            target = target_combo.currentData() if target_combo.isVisible() else None
            tgt_players = [pl for pl, cb in target_checkboxes.values() if cb.isChecked()] if target_checks_widget.isVisible() else None
            result = self.operations.submit_move(player, 'lobby', amount=amt, option_id=option_id, target_player=target, target_players=tgt_players)
            dlg.close()
            self.update_status_bar()
            title = "Lobbying Succeeded" if result['success'] else "Lobbying Failed"
            QMessageBox.information(self, title, result['message'])
            if hasattr(self, 'DisplayGovernmentInfo'):
                self.DisplayGovernmentInfo(player)

        ok_btn.clicked.connect(do_lobby)
        cancel_btn.clicked.connect(dlg.close)
        dlg.exec()

    def _district_info(self, seat_index: int) -> str:
        """A seat's district and who serves it."""
        ops = self.operations
        label = ops.district_label(seat_index)
        if not label:
            return ''
        names = [ops.get_player_name(ops.get_player_by_id(pid)) for pid in sorted(ops.district_service()[seat_index])]
        return f"{label}\nServed by {', '.join(names) if names else 'no company'}"

    def _show_district_on_map(self, player, seat_index: int) -> None:
        """Outline a seat's district on the player's map for a while and open the map."""
        import json
        ops = self.operations
        x0, y0, x1, y1 = ops.government_districts()[seat_index]
        corners = [self._grid_point_to_map_latlon(x, y, ops.get_map()) for x, y in ((x0, y0), (x1, y1))]
        tabs = self.player_tabs_dict.get(ops.get_player_id(player)) or {}
        view = tabs.get(f'map_web_view_{ops.get_player_id(player)}')
        page = self._safe_get_webview_page(view)
        if not page:
            return
        page.runJavaScript(f"if (window.showDistrict) {{ window.showDistrict({json.dumps(corners)}, "
                           f"{json.dumps(ops.district_label(seat_index))}); }} void 0;")
        widget = view
        while widget is not None:   # bring the map's tab to the front
            parent = widget.parentWidget()
            if isinstance(parent, QStackedWidget) and isinstance(parent.parentWidget(), QTabWidget):
                parent.parentWidget().setCurrentWidget(widget)
            widget = parent

    def _open_lobby_seat_dialog(self, player, seat_index: int):
        """Open lobby dialog to lobby a specific seat."""
        dlg = QDialog(self)
        dlg.setWindowTitle("Lobby Seat")
        dlg.setGeometry(200, 200, 400, 200)
        layout = QVBoxLayout()
        layout.addWidget(QLabel("Pay money to influence this seat to be favorable to you."))
        layout.addWidget(QLabel(self._district_info(seat_index)))
        gov = self.operations.game.get_government() if self.operations else None
        seats = list(getattr(gov, '_seats', []) or [])
        from government import UNAFFILIATED_SEAT
        if 0 <= seat_index < len(seats) and seats[seat_index] == UNAFFILIATED_SEAT:
            layout.addWidget(QLabel("This seat is unaffiliated until the next election: it is easier (cheaper) "
                                    "to win than a seat another company holds."))
        elif 0 <= seat_index < len(seats) and seats[seat_index] is None:
            from game_presets import ANTI_TRANSIT_PARTY_NAME
            layout.addWidget(QLabel(f"This seat belongs to the {ANTI_TRANSIT_PARTY_NAME}: it is easier (cheaper) "
                                    "to win than a seat another company holds."))
        amount_layout = QHBoxLayout()
        amount_layout.addWidget(QLabel("Amount ($):"))
        amount_spin = QSpinBox()
        amount_spin.setRange(self.operations.get_lobby_minimum_cost(), 100_000_000)
        amount_spin.setSingleStep(max(100, self.operations.get_lobby_default_amount('influence_seat') // 10))
        amount_spin.setValue(self.operations.get_lobby_default_amount('influence_seat', seat_index))
        amount_spin.setPrefix("$ ")
        amount_spin.setGroupSeparatorShown(True)
        amount_layout.addWidget(amount_spin)
        layout.addLayout(amount_layout)
        chance_label = QLabel()
        def update_chance():
            chance = self.operations.get_seat_lobby_success_chance(player, amount_spin.value(), seat_index)
            chance_label.setText(f"Estimated success chance: {chance * 100:.0f}% (decided at the end of the turn)")
        amount_spin.valueChanged.connect(update_chance)
        update_chance()
        layout.addWidget(chance_label)
        layout.addWidget(QLabel(f"Your money: ${fmt_money(self.operations.get_player_money(player))}"))
        btn_layout = QHBoxLayout()
        ok_btn = QPushButton("Lobby")
        cancel_btn = QPushButton("Cancel")
        btn_layout.addWidget(ok_btn)
        btn_layout.addWidget(cancel_btn)
        layout.addLayout(btn_layout)
        dlg.setLayout(layout)

        def do_lobby():
            result = self.operations.submit_move(player, 'lobby', amount=amount_spin.value(), option_id='influence_seat', seat_index=seat_index)
            dlg.close()
            self.update_status_bar()
            QMessageBox.information(self, "Lobbying Succeeded" if result['success'] else "Lobbying Failed", result['message'])
            if hasattr(self, 'DisplayGovernmentInfo'):
                self.DisplayGovernmentInfo(player)
        ok_btn.clicked.connect(do_lobby)
        cancel_btn.clicked.connect(dlg.close)
        dlg.exec()

    def _open_lobby_leader_dialog(self, player):
        """Open lobby dialog to lobby the leader (tiebreaker)."""
        dlg = QDialog(self)
        dlg.setWindowTitle("Lobby Leader")
        dlg.setGeometry(200, 200, 400, 200)
        layout = QVBoxLayout()
        layout.addWidget(QLabel("Pay money to influence the leader to be favorable to you."))
        amount_layout = QHBoxLayout()
        amount_layout.addWidget(QLabel("Amount ($):"))
        amount_spin = QSpinBox()
        amount_spin.setRange(self.operations.get_lobby_minimum_cost(), 100_000_000)
        amount_spin.setSingleStep(max(100, self.operations.get_lobby_default_amount('influence_seat') // 10))
        amount_spin.setValue(self.operations.get_lobby_default_amount('influence_tiebreaker'))
        amount_spin.setPrefix("$ ")
        amount_spin.setGroupSeparatorShown(True)
        amount_layout.addWidget(amount_spin)
        layout.addLayout(amount_layout)
        chance_label = QLabel()
        def update_chance():
            chance = self.operations.get_lobby_success_chance(amount_spin.value(), 'influence_tiebreaker')
            chance_label.setText(f"Estimated success chance: {chance * 100:.0f}%")
        amount_spin.valueChanged.connect(update_chance)
        update_chance()
        layout.addWidget(chance_label)
        layout.addWidget(QLabel(f"Your money: ${fmt_money(self.operations.get_player_money(player))}"))
        btn_layout = QHBoxLayout()
        ok_btn = QPushButton("Lobby")
        cancel_btn = QPushButton("Cancel")
        btn_layout.addWidget(ok_btn)
        btn_layout.addWidget(cancel_btn)
        layout.addLayout(btn_layout)
        dlg.setLayout(layout)

        def do_lobby():
            result = self.operations.submit_move(player, 'lobby', amount=amount_spin.value(), option_id='influence_tiebreaker')
            dlg.close()
            self.update_status_bar()
            QMessageBox.information(self, "Lobbying Succeeded" if result['success'] else "Lobbying Failed", result['message'])
            if hasattr(self, 'DisplayGovernmentInfo'):
                self.DisplayGovernmentInfo(player)
        ok_btn.clicked.connect(do_lobby)
        cancel_btn.clicked.connect(dlg.close)
        dlg.exec()

    def refresh_construction_tab(self):
        
        if not self.operations:
            return
        
        if not hasattr(self, 'player_tabs_dict'):
            return
        
        build_queue = self.operations.get_build_queue()
        players = self.operations.get_players()
        
        for player_id, player_tabs_dict in list(self.player_tabs_dict.items()):
            in_progress_layout = player_tabs_dict.get('in_progress_layout')
            complete_jobs_layout = player_tabs_dict.get('complete_jobs_layout')
            for_other_player = player_tabs_dict.get('for_other_player', False)
            
            if in_progress_layout is None or complete_jobs_layout is None:
                continue
            try:
                # Clear existing widgets (layout may be deleted if tabs were rebuilt)
                _ = in_progress_layout.count()
            except RuntimeError:
                continue
            while in_progress_layout.count():
                child = in_progress_layout.takeAt(0)
                if child.widget():
                    child.widget().deleteLater()
            
            while complete_jobs_layout.count():
                child = complete_jobs_layout.takeAt(0)
                if child.widget():
                    child.widget().deleteLater()
            
            player = next((p for p in players if self.operations.get_player_id(p) == player_id), None)
            if not player:
                continue
            effective = self.operations.get_effective_player(player)
            if not for_other_player:
                from worker import CONSTRUCTION_WORKER
                self._add_worker_hire_row(in_progress_layout, effective or player, CONSTRUCTION_WORKER)
            # Show build queue for the company (effective player); merged humans see same jobs
            player_builds = [idx for idx, build in enumerate(build_queue) 
                           if build.get('player') and self.operations.get_effective_player(build.get('player')) == effective]
            
            if not player_builds:
                no_jobs_label = QLabel("No construction jobs in queue")
                in_progress_layout.addWidget(no_jobs_label)
                in_progress_layout.addStretch()
                complete_jobs_layout.addStretch()
                continue
            
            in_progress_label = QLabel("In-Progress Construction Jobs:")
            in_progress_label.setStyleSheet("font-weight: bold; font-size: 12pt;")
            in_progress_layout.addWidget(in_progress_label)
            
            for position, idx in enumerate(player_builds):
                build = build_queue[idx]
                build_type = build['type']
                
                turns_remaining = build.get('turns_remaining', None)
                if turns_remaining is not None:
                    turns_remaining = int(turns_remaining)
                build_player = build.get('player')
                if not build_player:
                    continue
                player_name = self.operations.get_player_name(build_player)
                
                # Create job widget
                job_widget = QWidget()
                job_layout = QVBoxLayout()
                job_widget.setLayout(job_layout)
                
                
                if build_type == 'line':
                    build_name = build['data'].get('name', 'Unnamed Line')
                    if 'segment_index' in build['data']:
                        segment_idx = build['data'].get('segment_index', 0)
                        total_segments = build['data'].get('total_segments', 1)
                        job_info = QLabel(f"Line: {build_name} (Segment {segment_idx + 1}/{total_segments})")
                    else:
                        job_info = QLabel(f"Line: {build_name}")
                elif build_type == 'line_extension':
                    build_name = build['data'].get('line_name', 'Unnamed Line')
                    if 'segment_index' in build['data']:
                        segment_idx = build['data'].get('segment_index', 0)
                        total_segments = build['data'].get('total_segments', 1)
                        direction = "End" if build['data'].get('extend_from_end', True) else "Beginning"
                        job_info = QLabel(f"Line Extension: {build_name} ({direction}, Segment {segment_idx + 1}/{total_segments})")
                    else:
                        direction = "End" if build['data'].get('extend_from_end', True) else "Beginning"
                        job_info = QLabel(f"Line Extension: {build_name} ({direction})")
                elif build_type == 'line_upgrade':
                    build_name = build['data'].get('line_name', 'Unnamed Line')
                    upgrades = build['data'].get('upgrades', [])
                    upgrade_names = []
                    if 'overhead' in upgrades:
                        upgrade_names.append('Overhead Wire')
                    if 'thirdrail' in upgrades:
                        upgrade_names.append('Third Rail')
                    if 'busway' in upgrades:
                        upgrade_names.append('Separated Busway')
                    upgrade_str = ' + '.join(upgrade_names) if upgrade_names else 'Unknown'
                    job_info = QLabel(f"Line Upgrade: {build_name} ({upgrade_str})")
                elif build_type == 'line_repair':
                    build_name = build['data'].get('line_name', 'Unnamed Line')
                    segments = int(build['data'].get('segments') or 1)
                    job_info = QLabel(
                        f"Repair: {build_name} ({segments} damaged segment{'s' if segments != 1 else ''})"
                    )
                else:
                    station_name = build['data'].get('name', 'Unnamed Station')
                    job_info = QLabel(f"Station: {station_name}")
                
                job_info.setStyleSheet("font-weight: bold;")
                job_layout.addWidget(job_info)
                
                
                assigned_workers = self.operations.get_build_assigned_workers(idx)
                needs_workers = self.operations.build_needs_construction_workers(build)
                
                if not needs_workers:
                    waiting_for = self.operations.station_build_waiting_for_lines(build)
                    if waiting_for:
                        turns_display = f"opens once line {', '.join(waiting_for)} is built"
                    else:
                        turns_display = "1 (opens at the end of this year)"
                elif turns_remaining is None:
                    turns_display = "N/A"
                else:
                    work_remaining = build.get('work_remaining')
                    if work_remaining is not None and assigned_workers > 0:
                        import math
                        actual_turns = max(1, int(math.ceil(work_remaining / assigned_workers)))
                        turns_display = f"{actual_turns} (with {assigned_workers} workers)"
                    else:
                        turns_display = f"{turns_remaining} (no workers assigned)"
                if needs_workers:
                    progress_info = QLabel(f"Player: {player_name} | Turns Remaining: {turns_display} | Workers: {assigned_workers}")
                else:
                    progress_info = QLabel(f"Player: {player_name} | Turns Remaining: {turns_display} | "
                                           f"No construction workers needed")
                job_layout.addWidget(progress_info)
                
                if not for_other_player and needs_workers:
                    worker_layout = QHBoxLayout()
                    worker_label = QLabel("Assign Workers:")
                    worker_spin = QSpinBox()
                    worker_spin.setMinimum(0)
                    total_rented = self.operations.get_player_construction_worker_count(build_player)
                    total_assigned_elsewhere = 0
                    for other_idx, other_build in enumerate(build_queue):
                        other_player = other_build.get('player')
                        if other_player and self.operations.get_player_id(other_player) == player_id and other_idx != idx:
                            total_assigned_elsewhere += self.operations.get_build_assigned_workers(other_idx)
                    available_workers = total_rented - total_assigned_elsewhere
                    worker_spin.setMaximum(max(0, available_workers))
                    worker_spin.setValue(assigned_workers)
                    worker_spin.valueChanged.connect(lambda val, i=idx: self.on_assign_workers(i, val))
                    worker_layout.addWidget(worker_label)
                    worker_layout.addWidget(worker_spin)
                    if available_workers < assigned_workers:
                        worker_layout.addWidget(QLabel(f"(Available: {available_workers}/{total_rented}, {assigned_workers - available_workers} unassigned)"))
                    else:
                        worker_layout.addWidget(QLabel(f"(Available: {available_workers}/{total_rented})"))
                    worker_layout.addStretch()
                    job_layout.addLayout(worker_layout)
                
                if not for_other_player:
                    button_layout = QHBoxLayout()
                    # Move past this company's own neighbouring job, never another company's.
                    if position > 0:
                        move_up_btn = QPushButton("Move Up")
                        move_up_btn.clicked.connect(
                            lambda checked, i=idx, t=player_builds[position - 1]: self.on_move_build_up(i, t))
                        button_layout.addWidget(move_up_btn)
                    if position < len(player_builds) - 1:
                        move_down_btn = QPushButton("Move Down")
                        move_down_btn.clicked.connect(
                            lambda checked, i=idx, t=player_builds[position + 1]: self.on_move_build_down(i, t))
                        button_layout.addWidget(move_down_btn)
                    cancel_btn = QPushButton("Cancel")
                    cancel_btn.setStyleSheet("background-color: #ff4444; color: white;")
                    cancel_btn.clicked.connect(lambda checked, i=idx: self.on_cancel_build(i))
                    button_layout.addWidget(cancel_btn)
                
                    button_layout.addStretch()
                    job_layout.addLayout(button_layout)
                
                
                separator = QFrame()
                separator.setFrameShape(QFrame.Shape.HLine)
                separator.setFrameShadow(QFrame.Shadow.Sunken)
                job_layout.addWidget(separator)
                
                in_progress_layout.addWidget(job_widget)
            
            in_progress_layout.addStretch()
            
            completed_label = QLabel("Completed Construction Jobs:")
            completed_label.setStyleSheet("font-weight: bold; font-size: 12pt;")
            complete_jobs_layout.addWidget(completed_label)
            
            completed_jobs = self.operations.get_completed_jobs()
            if completed_jobs is None:
                completed_jobs = []
            else:
                completed_jobs = list(completed_jobs)
            player_completed_jobs = [job for job in completed_jobs 
                                   if job.get('player') and self.operations.get_player_id(job.get('player')) == player_id]
            
            if not player_completed_jobs:
                no_completed_label = QLabel("No completed jobs yet.")
                complete_jobs_layout.addWidget(no_completed_label)
            else:
                for completed_job in player_completed_jobs:
                    job_type = completed_job.get('type')
                    if not job_type:
                        continue
                    completed_year = completed_job.get('completed_year', 'Unknown')
                    
                    job_widget = QWidget()
                    job_layout = QVBoxLayout()
                    job_widget.setLayout(job_layout)
                    
                    if job_type == 'line':
                        build_name = completed_job.get('data', {}).get('name', 'Unnamed Line')
                        if 'segment_index' in completed_job.get('data', {}):
                            segment_idx = completed_job.get('data', {}).get('segment_index', 0)
                            total_segments = completed_job.get('data', {}).get('total_segments', 1)
                            job_info = QLabel(f"Line: {build_name} (Segment {segment_idx + 1}/{total_segments})")
                        else:
                            job_info = QLabel(f"Line: {build_name}")
                    elif job_type == 'line_repair':
                        job_info = QLabel(f"Repair: {completed_job.get('data', {}).get('line_name', 'Unnamed Line')}")
                    else:
                        station_name = completed_job.get('data', {}).get('name', 'Unnamed Station')
                        job_info = QLabel(f"Station: {station_name}")
                    
                    job_info.setStyleSheet("font-weight: bold;")
                    job_layout.addWidget(job_info)
                    
                    completion_info = QLabel(f"Completed: Year {completed_year}")
                    job_layout.addWidget(completion_info)
                    
                    built_line_name = completed_job.get('data', {}).get('name', '')
                    built_line = self.operations.get_map().get_lines_by_name().get(built_line_name) if built_line_name else None
                    still_owned = (
                        built_line is not None
                        and self.operations.get_line_owner(built_line) is not None
                        and self.operations.get_player_id(self.operations.get_line_owner(built_line)) == player_id
                    )
                    if job_type == 'line' and not for_other_player and still_owned:
                        # Only for lines the player still owns (not since sold, merged or seized).
                        sell_btn = QPushButton("Sell Line to Marketplace")
                        def sell_line_to_marketplace():
                            current_player = self.operations.get_current_player(self.current_player_index)
                            if not current_player:
                                QMessageBox.warning(self, "Error", "No active player.")
                                return
                            line_name = completed_job.get('data', {}).get('name', '')
                            if not line_name:
                                QMessageBox.warning(self, "Error", "Line name not found.")
                                return
                            game_map = self.operations.get_map()
                            line = game_map.get_lines_by_name().get(line_name)
                            if not line:
                                QMessageBox.warning(self, "Error", f"Line '{line_name}' not found on map.")
                                return
                            owner = self.operations.get_line_owner(line)
                            if owner != current_player:
                                QMessageBox.warning(self, "Error", f"You do not own line '{line_name}'.")
                                return
                            reply = QMessageBox.question(self, "Sell Line", 
                                                         f"Are you sure you want to sell line '{line_name}' to the marketplace?",
                                                         QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
                            if reply == QMessageBox.StandardButton.Yes:
                                result = self.operations.submit_move(current_player, 'list_line_for_sale', line_name=line_name)
                                if result.get('listed'):
                                    QMessageBox.information(self, "Line Sold", f"Line '{line_name}' has been listed on the marketplace.")
                                else:
                                    QMessageBox.information(self, "Line Removed", f"Pending work on '{line_name}' was cancelled.")
                                self._refresh_after_human_line_build()
                                self.DisplayMarketplaceInfo()
                        sell_btn.clicked.connect(sell_line_to_marketplace)
                        job_layout.addWidget(sell_btn)
                    separator = QFrame()
                    separator.setFrameShape(QFrame.Shape.HLine)
                    separator.setFrameShadow(QFrame.Shadow.Sunken)
                    job_layout.addWidget(separator)
                    complete_jobs_layout.addWidget(job_widget)
            complete_jobs_layout.addStretch()
    
    def on_assign_workers(self, build_index: int, num_workers: int):
        
        try:
            self.operations.submit_move(self._acting_player(), 'assign_workers_to_build', build_index=build_index, num_workers=num_workers)
            # Don't auto-assign unassigned workers here - let user have full control
            # Auto-assignment only happens when workers are rented or at turn start
            self.refresh_construction_tab()
        except Exception as e:
            QMessageBox.warning(self, "Error", f"Failed to assign workers: {str(e)}")
    
    def on_move_build_up(self, build_index: int, target_index: int = None):
        try:
            if target_index is None:
                target_index = build_index - 1
            self.operations.submit_move(self._acting_player(), 'reorder_build', old_index=build_index, new_index=target_index)
            self.refresh_construction_tab()
        except Exception as e:
            QMessageBox.warning(self, "Error", f"Failed to move build: {str(e)}")
    
    def on_move_build_down(self, build_index: int, target_index: int = None):
        try:
            if target_index is None:
                target_index = build_index + 1
            self.operations.submit_move(self._acting_player(), 'reorder_build', old_index=build_index, new_index=target_index)
            self.refresh_construction_tab()
        except Exception as e:
            QMessageBox.warning(self, "Error", f"Failed to move build: {str(e)}")
    
    def _acting_player(self):
        """The company the person at this window plays (moves are made for it)."""
        return self.operations.get_current_player(self.current_player_index)

    def on_cancel_build(self, build_index: int):
        reply = QMessageBox.question(self, "Cancel Build", 
                                     "Are you sure you want to cancel this build? You will receive a 50% refund.",
                                     QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply == QMessageBox.StandardButton.Yes:
            try:
                result = self.operations.submit_move(self._acting_player(), 'cancel_build', build_index=build_index)
                QMessageBox.information(self, "Build Cancelled", 
                                       f"Build cancelled. Refund: ${fmt_money(result['refund'])}")
                self.refresh_construction_tab()
            except Exception as e:
                QMessageBox.warning(self, "Error", f"Failed to cancel build: {str(e)}")


# --- Networked extensions ---

# --- Networked play ---------------------------------------------------------
try:
    from network_client import NetworkClient, NetworkThread
    from message_protocol import parse_server_address
    NETWORKING_AVAILABLE = True
except ImportError:
    NETWORKING_AVAILABLE = False
    parse_server_address = None
    logger.warning("Networking not available. Install aiohttp and python-socketio to enable multiplayer.")


class RulesetEditorDialog(QDialog):
    """Create and edit rulesets: RULES.md, VEHICLES.md, vehicles.json, events.json, news.json, organizations.json."""

    def __init__(self, parent=None, initial_tab: int = 0):
        super().__init__(parent)
        from ruleset_loader import ensure_rulesets_layout, get_active_ruleset
        ensure_rulesets_layout()
        apply_application_logo(self)
        self.setWindowTitle("Ruleset Editor")
        self.setMinimumSize(760, 560)
        self._ruleset_name = get_active_ruleset()
        self._baseline = None
        self._loading = False
        root = QVBoxLayout()
        self.setLayout(root)

        top = QHBoxLayout()
        top.addWidget(QLabel("Ruleset:"))
        self.ruleset_combo = QComboBox()
        self.ruleset_combo.currentIndexChanged.connect(self._on_ruleset_combo_index_changed)
        top.addWidget(self.ruleset_combo, 1)
        new_btn = QPushButton("New…")
        new_btn.clicked.connect(self._on_new_ruleset)
        dup_btn = QPushButton("Duplicate…")
        dup_btn.clicked.connect(self._on_duplicate_ruleset)
        self.delete_btn = QPushButton("Delete…")
        self.delete_btn.clicked.connect(self._on_delete_ruleset)
        top.addWidget(new_btn)
        top.addWidget(dup_btn)
        top.addWidget(self.delete_btn)
        root.addLayout(top)

        desc_row = QHBoxLayout()
        desc_row.addWidget(QLabel("Description:"))
        self.description_edit = QLineEdit()
        desc_row.addWidget(self.description_edit, 1)
        root.addLayout(desc_row)

        self.tabs = QTabWidget()
        self.rules_edit = QPlainTextEdit()
        self.vehicles_md_edit = QPlainTextEdit()
        self.vehicles_json_edit = QPlainTextEdit()
        self.events_json_edit = QPlainTextEdit()
        self.news_json_edit = QPlainTextEdit()
        self.agencies_table = QTableWidget(0, 4)
        self.agencies_table.setHorizontalHeaderLabels(
            ["Name", "Activation year", "Description", "Excuse causes (* = all, or comma-separated)"]
        )
        self.agencies_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.agencies_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.transit_companies_edit = QPlainTextEdit()
        self.transit_companies_edit.setPlaceholderText("One transit company name per line")
        self.default_line_names_edit = QPlainTextEdit()
        self.default_line_names_edit.setPlaceholderText("Optional default line names, one per line")
        self._editor_widgets = (
            self.rules_edit,
            self.vehicles_md_edit,
            self.vehicles_json_edit,
            self.events_json_edit,
            self.news_json_edit,
            self.transit_companies_edit,
            self.default_line_names_edit,
        )
        self._agency_edit_triggers = (
            QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.SelectedClicked
            | QAbstractItemView.EditTrigger.AnyKeyPressed
        )
        self._tab_save_buttons = []
        self._regen_vehicles_btn = None
        for label, editor in (
            ("RULES.md", self.rules_edit),
            ("VEHICLES.md", self.vehicles_md_edit),
            ("vehicles.json", self.vehicles_json_edit),
            ("events.json", self.events_json_edit),
        ):
            tab = QWidget()
            lay = QVBoxLayout()
            tab.setLayout(lay)
            lay.addWidget(editor)
            save_row = QHBoxLayout()
            save_btn = QPushButton(f"Save {label}")
            save_btn.clicked.connect(lambda checked=False, lbl=label: self._save_tab(lbl))
            self._tab_save_buttons.append(save_btn)
            if label == "VEHICLES.md":
                regen_btn = QPushButton("Regenerate from vehicles.json")
                regen_btn.clicked.connect(self._regenerate_vehicles_md)
                self._regen_vehicles_btn = regen_btn
                save_row.addWidget(regen_btn)
            save_row.addWidget(save_btn)
            save_row.addStretch()
            lay.addLayout(save_row)
            self.tabs.addTab(tab, label)
        self._build_news_tab()
        self._build_organizations_tab()
        root.addWidget(self.tabs)
        if 0 <= initial_tab < self.tabs.count():
            self.tabs.setCurrentIndex(initial_tab)

        self._default_readonly_label = QLabel("")
        self._default_readonly_label.setWordWrap(True)
        self._default_readonly_label.setStyleSheet("color: #a60; font-weight: bold;")
        root.addWidget(self._default_readonly_label)

        btn_row = QHBoxLayout()
        save_all_btn = QPushButton("Save All")
        save_all_btn.clicked.connect(self._save_all)
        save_active_btn = QPushButton("Save All && Set Active")
        save_active_btn.clicked.connect(self._save_all_and_set_active)
        set_active_btn = QPushButton("Set Active (use saved files)")
        set_active_btn.clicked.connect(self._on_set_active)
        self._save_all_btn = save_all_btn
        self._save_active_btn = save_active_btn
        self._set_active_btn = set_active_btn
        btn_row.addWidget(save_all_btn)
        btn_row.addWidget(save_active_btn)
        btn_row.addWidget(set_active_btn)
        btn_row.addStretch()
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self._on_close)
        btn_row.addWidget(close_btn)
        root.addLayout(btn_row)

        self._reload_ruleset_combo()
        self._load_all_editors()
        self._update_ruleset_permissions()

    def _editor_snapshot(self) -> dict:
        return {
            "rules_md": self.rules_edit.toPlainText(),
            "vehicles_md": self.vehicles_md_edit.toPlainText(),
            "vehicles_json": self.vehicles_json_edit.toPlainText(),
            "events_json": self.events_json_edit.toPlainText(),
            "news_json": self.news_json_edit.toPlainText(),
            "organizations_json": self._organizations_json_from_ui(),
            "description": self.description_edit.text(),
        }

    def _build_news_tab(self):
        tab = QWidget()
        lay = QVBoxLayout()
        tab.setLayout(lay)
        lay.addWidget(QLabel(
            "Yearly news filler articles. JSON with economy, politics, and oddities arrays.\n"
            "Economy/politics: [\"Headline\", \"Body text\"]. Oddities: [\"Headline\", \"Body\", min_year]."
        ))
        lay.addWidget(self.news_json_edit, 1)
        save_row = QHBoxLayout()
        save_btn = QPushButton("Save news.json")
        save_btn.clicked.connect(lambda checked=False: self._save_tab("news.json"))
        self._tab_save_buttons.append(save_btn)
        save_row.addWidget(save_btn)
        save_row.addStretch()
        lay.addLayout(save_row)
        self.tabs.addTab(tab, "news.json")

    def _build_organizations_tab(self):
        tab = QWidget()
        lay = QVBoxLayout()
        tab.setLayout(lay)
        lay.addWidget(QLabel(
            "Agencies (NIMBYs, EPA, etc.) can sue players. Use * in Excuse causes for any lawsuit type, "
            "or comma-separated causes (e.g. Environmental Damage)."
        ))
        agency_btns = QHBoxLayout()
        self._add_agency_btn = QPushButton("Add agency")
        self._add_agency_btn.clicked.connect(self._add_agency_row)
        self._remove_agency_btn = QPushButton("Remove selected")
        self._remove_agency_btn.clicked.connect(self._remove_selected_agency_rows)
        agency_btns.addWidget(self._add_agency_btn)
        agency_btns.addWidget(self._remove_agency_btn)
        agency_btns.addStretch()
        lay.addLayout(agency_btns)
        lay.addWidget(self.agencies_table)
        lay.addWidget(QLabel("Transit company names (one per line):"))
        lay.addWidget(self.transit_companies_edit, 1)
        lay.addWidget(QLabel("Default line names (optional, one per line):"))
        lay.addWidget(self.default_line_names_edit, 1)
        save_row = QHBoxLayout()
        save_btn = QPushButton("Save organizations.json")
        save_btn.clicked.connect(lambda checked=False: self._save_tab("organizations.json"))
        self._tab_save_buttons.append(save_btn)
        save_row.addWidget(save_btn)
        save_row.addStretch()
        lay.addLayout(save_row)
        self.tabs.addTab(tab, "organizations.json")

    def _organizations_json_from_ui(self) -> str:
        from ruleset_catalog import format_organizations_json

        agencies = []
        for row in range(self.agencies_table.rowCount()):
            def _cell(col, default=""):
                item = self.agencies_table.item(row, col)
                return item.text().strip() if item else default

            name = _cell(0)
            if not name:
                continue
            try:
                year = int(_cell(1, "1830"))
            except ValueError:
                year = 1830
            causes_raw = _cell(3, "*")
            if causes_raw in ("*", "all"):
                excuse_causes = ["*"]
            else:
                excuse_causes = [c.strip() for c in causes_raw.split(",") if c.strip()]
            agencies.append({
                "name": name,
                "activation_year": year,
                "description": _cell(2),
                "excuse_causes": excuse_causes or ["*"],
            })
        transit = [
            ln.strip()
            for ln in self.transit_companies_edit.toPlainText().splitlines()
            if ln.strip()
        ]
        default_lines = [
            ln.strip()
            for ln in self.default_line_names_edit.toPlainText().splitlines()
            if ln.strip()
        ]
        return format_organizations_json({
            "version": 1,
            "agencies": agencies,
            "transit_companies": transit,
            "default_line_names": default_lines,
        })

    def _load_organizations_into_ui(self, org: dict):
        self.agencies_table.setRowCount(0)
        for agency in org.get("agencies") or []:
            row = self.agencies_table.rowCount()
            self.agencies_table.insertRow(row)
            causes = agency.get("excuse_causes") or ["*"]
            if "*" in causes or "all" in causes:
                causes_text = "*"
            else:
                causes_text = ", ".join(str(c) for c in causes)
            values = (
                str(agency.get("name", "")),
                str(int(agency.get("activation_year", 1830))),
                str(agency.get("description", "")),
                causes_text,
            )
            for col, text in enumerate(values):
                self.agencies_table.setItem(row, col, QTableWidgetItem(text))
        self.transit_companies_edit.setPlainText(
            "\n".join(org.get("transit_companies") or [])
        )
        self.default_line_names_edit.setPlainText(
            "\n".join(org.get("default_line_names") or [])
        )

    def _add_agency_row(self):
        row = self.agencies_table.rowCount()
        self.agencies_table.insertRow(row)
        for col, text in enumerate(("New Agency", "1900", "", "*")):
            self.agencies_table.setItem(row, col, QTableWidgetItem(text))

    def _remove_selected_agency_rows(self):
        rows = sorted({idx.row() for idx in self.agencies_table.selectedIndexes()}, reverse=True)
        for row in rows:
            self.agencies_table.removeRow(row)

    def _is_dirty(self) -> bool:
        if self._baseline is None:
            return False
        return self._editor_snapshot() != self._baseline

    def _prompt_save_if_dirty(self) -> bool:
        """Return True if OK to discard or after save; False if user cancelled."""
        if not self._is_dirty():
            return True
        reply = QMessageBox.question(
            self,
            "Unsaved changes",
            f"Save changes to ruleset '{self._ruleset_name}' before continuing?",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )
        if reply == QMessageBox.StandardButton.Cancel:
            return False
        if reply == QMessageBox.StandardButton.Save:
            if not self._save_all(silent=False):
                return False
        return True

    def _reload_ruleset_combo(self):
        from ruleset_loader import list_rulesets, get_active_ruleset
        self.ruleset_combo.blockSignals(True)
        self.ruleset_combo.clear()
        for name in list_rulesets():
            self.ruleset_combo.addItem(name)
        idx = self.ruleset_combo.findText(self._ruleset_name or get_active_ruleset())
        if idx >= 0:
            self.ruleset_combo.setCurrentIndex(idx)
        self.ruleset_combo.blockSignals(False)

    def _on_ruleset_combo_index_changed(self, index: int):
        if self._loading or index < 0:
            return
        name = self.ruleset_combo.currentText()
        if not name or name == self._ruleset_name:
            return
        if not self._prompt_save_if_dirty():
            self._reload_ruleset_combo()
            return
        self._ruleset_name = name
        self._load_all_editors()

    def _load_all_editors(self):
        from ruleset_loader import read_ruleset_bundle
        self._loading = True
        bundle = read_ruleset_bundle(self._ruleset_name)
        self.rules_edit.setPlainText(bundle["rules_md"])
        self.vehicles_md_edit.setPlainText(bundle["vehicles_md"])
        self.vehicles_json_edit.setPlainText(bundle["vehicles_json"])
        self.events_json_edit.setPlainText(bundle["events_json"])
        self.news_json_edit.setPlainText(bundle.get("news_json", "{}"))
        from ruleset_catalog import parse_organizations_json
        org = parse_organizations_json(bundle.get("organizations_json", "{}"))
        self._load_organizations_into_ui(org)
        self.description_edit.setText(bundle.get("description", ""))
        self._baseline = self._editor_snapshot()
        self._loading = False
        self._update_ruleset_permissions()

    def _update_ruleset_permissions(self):
        from ruleset_loader import is_default_ruleset

        readonly = is_default_ruleset(self._ruleset_name)
        for editor in self._editor_widgets:
            editor.setReadOnly(readonly)
        self.description_edit.setReadOnly(readonly)
        if readonly:
            self.agencies_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        else:
            self.agencies_table.setEditTriggers(self._agency_edit_triggers)
        self._add_agency_btn.setEnabled(not readonly)
        self._remove_agency_btn.setEnabled(not readonly)
        for btn in self._tab_save_buttons:
            btn.setEnabled(not readonly)
        if self._regen_vehicles_btn:
            self._regen_vehicles_btn.setEnabled(not readonly)
        self._save_all_btn.setEnabled(not readonly)
        self._save_active_btn.setEnabled(not readonly)
        self.delete_btn.setEnabled(not readonly)
        self.delete_btn.setToolTip(
            "The default ruleset cannot be deleted."
            if readonly
            else "Delete this custom ruleset from disk."
        )
        if readonly:
            self._default_readonly_label.setText(
                "The default ruleset is read-only. Use Duplicate… to create an editable copy."
            )
        else:
            self._default_readonly_label.setText("")

    def _save_all(self, silent: bool = False) -> bool:
        from ruleset_loader import is_default_ruleset, save_ruleset_bundle, read_vehicles_markdown
        if is_default_ruleset(self._ruleset_name):
            QMessageBox.information(
                self,
                "Default ruleset",
                "The default ruleset cannot be edited. Duplicate it to create a custom ruleset.",
            )
            return False
        snap = self._editor_snapshot()
        try:
            save_ruleset_bundle(
                self._ruleset_name,
                rules_md=snap["rules_md"],
                vehicles_md=snap["vehicles_md"],
                vehicles_json=snap["vehicles_json"],
                events_json=snap["events_json"],
                news_json=snap["news_json"],
                organizations_json=snap["organizations_json"],
                description=snap["description"],
            )
            self.vehicles_md_edit.setPlainText(read_vehicles_markdown(self._ruleset_name))
            self._baseline = self._editor_snapshot()
            if not silent:
                QMessageBox.information(
                    self, "Saved",
                    f"All files saved for ruleset '{self._ruleset_name}'.",
                )
            return True
        except Exception as e:
            QMessageBox.warning(self, "Save failed", str(e))
            return False

    def _save_tab(self, label: str):
        if self._save_all(silent=True):
            QMessageBox.information(self, "Saved", f"{label} saved for ruleset '{self._ruleset_name}'.")

    def _regenerate_vehicles_md(self):
        from ruleset_loader import regenerate_vehicles_md, read_vehicles_markdown
        try:
            regenerate_vehicles_md(self._ruleset_name)
            self.vehicles_md_edit.setPlainText(read_vehicles_markdown(self._ruleset_name))
            self._baseline = self._editor_snapshot()
            QMessageBox.information(self, "Regenerated", "VEHICLES.md updated from vehicle registry.")
        except Exception as e:
            QMessageBox.warning(self, "Regenerate failed", str(e))

    def _save_all_and_set_active(self):
        if self._save_all(silent=True):
            self._on_set_active()

    def _on_new_ruleset(self):
        if not self._prompt_save_if_dirty():
            return
        from ruleset_loader import create_ruleset
        name, ok = QInputDialog.getText(self, "New Ruleset", "Ruleset name:")
        if not ok or not name.strip():
            return
        try:
            safe = create_ruleset(name.strip(), copy_from=self._ruleset_name, set_active=False)
            self._ruleset_name = safe
            self._reload_ruleset_combo()
            self._load_all_editors()
        except Exception as e:
            QMessageBox.warning(self, "Error", str(e))

    def _on_duplicate_ruleset(self):
        if not self._prompt_save_if_dirty():
            return
        from ruleset_loader import create_ruleset
        name, ok = QInputDialog.getText(self, "Duplicate Ruleset", "New ruleset name:")
        if not ok or not name.strip():
            return
        try:
            if self._is_dirty():
                self._save_all(silent=True)
            safe = create_ruleset(name.strip(), copy_from=self._ruleset_name, set_active=False)
            self._ruleset_name = safe
            self._reload_ruleset_combo()
            self._load_all_editors()
        except Exception as e:
            QMessageBox.warning(self, "Error", str(e))

    def _on_delete_ruleset(self):
        from ruleset_loader import delete_ruleset, is_default_ruleset, get_active_ruleset
        if is_default_ruleset(self._ruleset_name):
            QMessageBox.information(
                self, "Default ruleset",
                "The default ruleset cannot be deleted. Duplicate it to create a custom ruleset.",
            )
            return
        reply = QMessageBox.question(
            self, "Delete ruleset",
            f"Delete ruleset '{self._ruleset_name}' permanently?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        try:
            name = self._ruleset_name
            delete_ruleset(name)
            self._ruleset_name = get_active_ruleset()
            self._reload_ruleset_combo()
            self._load_all_editors()
        except Exception as e:
            QMessageBox.warning(self, "Error", str(e))

    def _on_set_active(self):
        from ruleset_loader import set_active_ruleset, activate_vehicle_registry_for_ruleset
        try:
            set_active_ruleset(self._ruleset_name)
            activate_vehicle_registry_for_ruleset(self._ruleset_name)
            QMessageBox.information(
                self, "Active ruleset",
                f"'{self._ruleset_name}' is now active (new games use its saved files).",
            )
        except Exception as e:
            QMessageBox.warning(self, "Error", str(e))

    def _on_close(self):
        if self._prompt_save_if_dirty():
            self.accept()

    def reject(self):
        self._on_close()


class GameModeDialog(QDialog):
    """Dialog to choose between local and networked gameplay"""
    
    def __init__(self, parent=None):
        super().__init__(parent)
        from ruleset_loader import ensure_rulesets_layout, get_active_ruleset
        ensure_rulesets_layout()
        self.setWindowTitle("GoCommuter - Choose Game Mode")
        apply_application_logo(self)
        self.setGeometry(300, 300, 520, 640)
        self.setModal(True)
        
        layout = QVBoxLayout()
        self.setLayout(layout)

        splash_path = APP_SPLASH_PATH if APP_SPLASH_PATH.is_file() else APP_LOGO_PATH
        if splash_path.is_file():
            splash_label = QLabel()
            pixmap = QPixmap(str(splash_path))
            if not pixmap.isNull():
                splash_label.setPixmap(pixmap.scaled(
                    480, 280,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                ))
                splash_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
                layout.addWidget(splash_label)
        
        title = QLabel("Welcome to GoCommuter!")
        title.setStyleSheet("font-size: 18px; font-weight: bold;")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)

        active_rs = get_active_ruleset()
        self.ruleset_label = QLabel(f"Ruleset: {active_rs} (change in Game settings before starting)")
        self.ruleset_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.ruleset_label.setStyleSheet("color: #666; font-size: 11px;")
        layout.addWidget(self.ruleset_label)
        
        instructions = QLabel("Choose how you want to play:")
        layout.addWidget(instructions)
        
        button_layout = QVBoxLayout()
        
        self.local_button = QPushButton("Play on PC (Local)")
        self.local_button.setMinimumHeight(50)
        self.local_button.clicked.connect(self.accept_local)
        button_layout.addWidget(self.local_button)
        
        self.network_button = QPushButton("Play Networked (Multiplayer)")
        self.network_button.setMinimumHeight(50)
        self.network_button.clicked.connect(self.accept_network)
        button_layout.addWidget(self.network_button)

        self.rulesets_button = QPushButton("Manage Rulesets…")
        self.rulesets_button.setMinimumHeight(44)
        self.rulesets_button.clicked.connect(self._open_ruleset_editor)
        button_layout.addWidget(self.rulesets_button)
        
        layout.addLayout(button_layout)
        
        self.choice = None  # 'local' or 'network'

    def _open_ruleset_editor(self):
        dlg = RulesetEditorDialog(self)
        if dlg.exec():
            from ruleset_loader import get_active_ruleset
            self.ruleset_label.setText(
                f"Ruleset: {get_active_ruleset()} (change in Game settings before starting)"
            )
    
    def accept_local(self):
        self.choice = 'local'
        self.accept()
    
    def accept_network(self):
        if NETWORKING_AVAILABLE:
            self.choice = 'network'
            self.accept()
        else:
            from PyQt6.QtWidgets import QMessageBox
            reply = QMessageBox.question(self, "Networking Libraries Required", 
                              "Networking libraries (aiohttp and python-socketio) are not installed.\n\n"
                              "Would you like to continue anyway? (You'll need to install the libraries to use multiplayer.)",
                              QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if reply == QMessageBox.StandardButton.Yes:
                self.choice = 'network'
                self.accept()


class NetworkedMainWindow(MainWindow):
    """MainWindow with networking support"""
    
    def __init__(self, network_mode=False):
        super().__init__()
        
        # If network mode, add network settings tab
        if network_mode:
            self.setup_network_tabs()
    
    def setup_network_tabs(self):
        """Setup the network settings tab alongside the game tab; who is connected is shown in the
        setup's Players sub-tab"""
        # The game tab is already created by parent __init__
        self.setup_players_ui()
        
        # Create Network Settings tab
        self.network_tab = QWidget()
        self.network_layout = QVBoxLayout()
        self.network_tab.setLayout(self.network_layout)
        
        self.tabs.insertTab(1, self.network_tab, "Network Settings")
        
        # Add network settings UI
        self.setup_network_settings_ui()
    
    def setup_players_ui(self):
        """The connected players, at the top of the setup's Players sub-tab"""
        self.players_list_label = QLabel("No players connected to server")
        self.players_list_label.setWordWrap(True)
        self.player_settings_layout.insertWidget(1, self.players_list_label)
    
    def update_players_tab(self):
        """Update the list of connected players"""
        if not hasattr(self, 'players_list_label'):
            return
        
        if not self.is_network_mode or not self.network_client or not self.network_client.connected_flag:
            self.players_list_label.setText("Not connected to server. Connect first in the Network Settings tab.")
            return
        
        # Show players from current game session
        if hasattr(self, 'ui') and self.operations:
            players = self.operations.get_players()
            if players:
                player_names = [self.operations.get_player_name(p) for p in players]
                player_list_text = "Players connected to server:\n\n"
                for i, name in enumerate(player_names, 1):
                    # Highlight current player
                    if i - 1 == self.current_player_index:
                        player_list_text += f"{i}. {name} (You)\n"
                    else:
                        player_list_text += f"{i}. {name}\n"
                self.players_list_label.setText(player_list_text)
            else:
                self.players_list_label.setText("No players in current game session.")
        else:
            self.players_list_label.setText("No game session active. Create or join a game first.")
    
    def setup_network_settings_ui(self):
        """Setup the network settings tab UI"""
        # Title
        title = QLabel("Network Settings")
        title.setStyleSheet("font-size: 16px; font-weight: bold;")
        self.network_layout.addWidget(title)
        
        self.network_layout.addWidget(QLabel(""))  # Spacing
        
        # Server host (IP or hostname) and port
        host_layout = QHBoxLayout()
        host_layout.addWidget(QLabel("Server IP/Host:"))
        self.server_host_input = QLineEdit("localhost")
        self.server_host_input.setPlaceholderText("e.g. 192.168.1.5 or localhost")
        host_layout.addWidget(self.server_host_input)
        self.network_layout.addLayout(host_layout)

        port_layout = QHBoxLayout()
        port_layout.addWidget(QLabel("Port:"))
        from PyQt6.QtWidgets import QSpinBox
        self.server_port_spin = QSpinBox()
        self.server_port_spin.setRange(1, 65535)
        self.server_port_spin.setValue(8080)
        port_layout.addWidget(self.server_port_spin)
        port_layout.addStretch()
        self.network_layout.addLayout(port_layout)

        # Legacy alias for tests / older code paths
        self.server_url_input = self.server_host_input
        
        self.network_layout.addWidget(QLabel(""))  # Spacing
        
        # Connection status
        self.network_status_label = QLabel("Status: Not connected")
        self.network_status_label.setStyleSheet("font-weight: bold;")
        self.network_layout.addWidget(self.network_status_label)
        
        self.network_layout.addWidget(QLabel(""))  # Spacing
        
        # Connect/Disconnect button
        button_layout = QHBoxLayout()
        self.connect_button = QPushButton("Connect to Server")
        self.connect_button.clicked.connect(self.connect_to_server)
        button_layout.addWidget(self.connect_button)
        
        self.disconnect_button = QPushButton("Disconnect")
        self.disconnect_button.clicked.connect(self.disconnect_from_server)
        self.disconnect_button.setEnabled(False)
        button_layout.addWidget(self.disconnect_button)
        
        self.network_layout.addLayout(button_layout)
        
        self.network_layout.addWidget(QLabel(""))  # Spacing

        # Optional local server hosting
        host_server_layout = QHBoxLayout()
        self.start_server_button = QPushButton("Start Local Server")
        self.start_server_button.clicked.connect(self._start_local_server)
        host_server_layout.addWidget(self.start_server_button)
        self.stop_server_button = QPushButton("Stop Local Server")
        self.stop_server_button.clicked.connect(self._stop_local_server)
        self.stop_server_button.setEnabled(False)
        host_server_layout.addWidget(self.stop_server_button)
        self.network_layout.addLayout(host_server_layout)
        
        self.network_layout.addWidget(QLabel(""))  # Spacing
        
        # Session info
        self.session_info_label = QLabel("Session ID: None")
        self.network_layout.addWidget(self.session_info_label)
        
        self.network_layout.addWidget(QLabel(""))  # Spacing
        
        # Join game section
        join_layout = QVBoxLayout()
        join_layout.addWidget(QLabel("Join Existing Game:"))
        
        join_input_layout = QHBoxLayout()
        self.join_session_input = QLineEdit()
        self.join_session_input.setPlaceholderText("Enter session ID")
        join_input_layout.addWidget(self.join_session_input)
        
        self.join_button = QPushButton("Join Game")
        self.join_button.clicked.connect(self.join_existing_game)
        self.join_button.setEnabled(True)  # Enabled by default
        join_input_layout.addWidget(self.join_button)
        join_layout.addLayout(join_input_layout)
        
        self.network_layout.addLayout(join_layout)
        
        self.network_layout.addStretch()  # Push everything to top
    
    def _get_server_url_from_inputs(self) -> str:
        """Build normalized server URL from host and port inputs."""
        host = self.server_host_input.text().strip()
        port = self.server_port_spin.value()
        return parse_server_address(host, port=port)

    def _start_local_server(self):
        """Start server.py as a subprocess on the configured port."""
        if not NETWORKING_AVAILABLE:
            QMessageBox.warning(self, "Networking Not Available",
                              "Networking libraries not installed.")
            return
        if getattr(self, '_local_server_process', None) and self._local_server_process.poll() is None:
            QMessageBox.information(self, "Server Running", "Local server is already running.")
            return
        import subprocess
        port = self.server_port_spin.value()
        server_script = Path(__file__).resolve().parent / "server.py"
        try:
            self._local_server_process = subprocess.Popen(
                [sys.executable, str(server_script), str(port)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception as e:
            QMessageBox.warning(self, "Server Error", f"Failed to start local server: {e}")
            return
        self.start_server_button.setEnabled(False)
        self.stop_server_button.setEnabled(True)
        if hasattr(self, 'network_status_label'):
            self.network_status_label.setText(f"Status: Local server started on port {port}")

    def _stop_local_server(self):
        """Stop locally hosted server subprocess."""
        server_proc = getattr(self, '_local_server_process', None)
        if server_proc is None or server_proc.poll() is not None:
            self._local_server_process = None
            self.start_server_button.setEnabled(True)
            self.stop_server_button.setEnabled(False)
            return
        try:
            server_proc.terminate()
            server_proc.wait(timeout=3)
        except Exception:
            try:
                server_proc.kill()
            except Exception:
                pass
        self._local_server_process = None
        self.start_server_button.setEnabled(True)
        self.stop_server_button.setEnabled(False)
        if hasattr(self, 'network_status_label') and not getattr(self, 'network_client', None):
            self.network_status_label.setText("Status: Local server stopped")
    
    def _create_network_client(self, server_url: str):
        """Create the client, wire its signals to this lobby window and start its thread."""
        self.network_client = NetworkClient(server_url)
        self.is_network_mode = True
        client = self.network_client
        client.connected.connect(self.on_network_connected)
        client.disconnected.connect(self.on_network_disconnected)
        client.game_created.connect(self.on_network_game_created)
        client.game_state_received.connect(self.on_network_game_state_received)
        client.error_received.connect(self.on_network_error)
        client.player_joined.connect(self.on_network_player_joined)
        client.settings_updated.connect(self.on_settings_updated)
        client.lobby_players.connect(self.on_lobby_players)
        self.setup_settings_sync()
        self.network_thread = NetworkThread(client)
        self.network_thread.start()

    def _release_network_client(self):
        """Disconnect this lobby window from the client (the game window takes it over)."""
        client = self.network_client
        if client is not None:
            for signal, slot in (
                (client.connected, self.on_network_connected),
                (client.disconnected, self.on_network_disconnected),
                (client.game_created, self.on_network_game_created),
                (client.game_state_received, self.on_network_game_state_received),
                (client.error_received, self.on_network_error),
                (client.player_joined, self.on_network_player_joined),
                (client.settings_updated, self.on_settings_updated),
                (client.lobby_players, self.on_lobby_players),
            ):
                try:
                    signal.disconnect(slot)
                except (TypeError, RuntimeError):
                    pass
        self.network_client = None
        self.network_thread = None
        self._local_server_process = None

    def connect_to_server(self):
        """Connect to the game server"""
        if not NETWORKING_AVAILABLE:
            QMessageBox.warning(self, "Networking Not Available",
                              "Networking libraries not installed. Install aiohttp and python-socketio.")
            return
        try:
            server_url = self._get_server_url_from_inputs()
            self._create_network_client(server_url)
            self.network_status_label.setText(f"Status: Connecting to {server_url}...")
            self.connect_button.setEnabled(False)
            self.server_host_input.setEnabled(False)
            self.server_port_spin.setEnabled(False)
        except ValueError as e:
            QMessageBox.warning(self, "Invalid Server Address", str(e))
            self.network_status_label.setText("Status: Invalid address")
            self.connect_button.setEnabled(True)
        except Exception as e:
            QMessageBox.warning(self, "Connection Error", f"Failed to connect to server: {str(e)}\n\nMake sure the server is running.")
            self.network_status_label.setText("Status: Connection failed")
            self.connect_button.setEnabled(True)
            self.server_host_input.setEnabled(True)
            self.server_port_spin.setEnabled(True)

    def disconnect_from_server(self):
        """Disconnect from the game server"""
        if self.network_client:
            self.network_client.disconnect_from_server()
        if self.network_thread is not None:
            try:
                if self.network_thread.isRunning():
                    self.network_thread.wait(2000)
            except Exception:
                pass
            self.network_thread = None
        self.network_status_label.setText("Status: Disconnected")
        self.connect_button.setEnabled(True)
        self.disconnect_button.setEnabled(False)
        self.server_host_input.setEnabled(True)
        self.server_port_spin.setEnabled(True)
        self.session_info_label.setText("Session ID: None")
        self.network_session_id = None
    
    def join_existing_game(self):
        """Join an existing game session"""
        session_id = self.join_session_input.text().strip()
        if not session_id:
            QMessageBox.warning(self, "Invalid Session ID", "Please enter a session ID")
            return

        def join():
            self.network_client.join_game(session_id)
            if hasattr(self, 'network_status_label'):
                self.network_status_label.setText(f"Status: Joining game {session_id[:8]}...")

        if self.network_client and self.network_client.connected_flag:
            join()
            return
        try:
            self._create_network_client(self._get_server_url_from_inputs())
        except ValueError as e:
            QMessageBox.warning(self, "Invalid Server Address", str(e))
            return

        def join_after_connect():
            if self.network_client and self.network_client.connected_flag:
                join()
            else:
                QMessageBox.warning(self, "Connection Failed", "Could not connect to server. Please check the server URL.")
        QTimer.singleShot(1000, join_after_connect)  # give the connection a moment

    def on_start_game_clicked(self):
        """Ask the server to start the game with this window's settings (or to join the one it is
        running). Not connected: a local game, only after asking, as nobody else would be in it."""
        if self.is_network_mode and self.network_client and self.network_client.connected_flag:
            if not self._lobby_game_running() and not self._confirm_pregame_applied():
                return
            names, settings, _ai_watch = self.collect_new_game_settings()
            self.network_client.start_game_on_server(
                player_names=names,
                operations_kwargs=self.new_game_operations_kwargs(**settings),
            )
        else:
            answer = QMessageBox.question(
                self, "Not Connected",
                "This window is not connected to a server, so the other players would not be in this "
                "game: it would be a separate game with its own map.\n\n"
                "To play together, connect in the Network Settings tab first (everyone to the same "
                "server address).\n\nStart a local game on this computer anyway?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer == QMessageBox.StandardButton.Yes:
                super().on_start_game_clicked()

    def on_network_connected(self, data):
        """Handle network connection"""
        if hasattr(self, 'network_status_label'):
            self.network_status_label.setText(
                f"Status: Connected to {getattr(self.network_client, 'server_url', '')}")
        if hasattr(self, 'disconnect_button'):
            self.disconnect_button.setEnabled(True)
    
    def on_network_disconnected(self):
        """Handle network disconnection - re-enable connect so user can retry"""
        if hasattr(self, 'network_status_label'):
            self.network_status_label.setText("Status: Disconnected")
        self._refresh_lobby_identity()
        if hasattr(self, 'connect_button'):
            self.connect_button.setEnabled(True)
        if hasattr(self, 'server_host_input'):
            self.server_host_input.setEnabled(True)
        if hasattr(self, 'server_port_spin'):
            self.server_port_spin.setEnabled(True)
        if hasattr(self, 'disconnect_button'):
            self.disconnect_button.setEnabled(False)
    
    def on_network_game_created(self, data):
        """Handle game creation on server - close current window and create new gameplay window"""
        logger.debug("on_network_game_created called with data: %s", data.keys())
        self.network_session_id = data.get('session_id')
        assigned_player_id = data.get('player_id', 0)
        
        logger.debug("Creating game window for player %s, session %s", assigned_player_id, self.network_session_id)
        
        # Deserialize and set up local game state
        game_state = data.get('game_state', {})
        if not game_state:
            logger.error("No game_state in data")
            QMessageBox.warning(self, "Error", "No game state received from server")
            return
        
        logger.debug("Received game_state keys: %s", list(game_state.keys()))
        try:
            game = self.network_client.deserialize_game_state(game_state)
            logger.debug("deserialize_game_state returned: %s, type: %s", game, type(game))
            if game is None:
                error_msg = ("Failed to deserialize game state from server.\n\n"
                            "Check console output for detailed error information.")
                logger.error("deserialize_game_state returned None")
                QMessageBox.warning(self, "Deserialization Error", error_msg)
                return
            if not hasattr(game, 'get_players'):
                error_msg = ("Deserialized object is not a valid Game object.\n\n"
                            f"Type: {type(game)}\n"
                            "Check console output for detailed error information.")
                logger.error("Deserialized object missing get_players method. Type: %s", type(game))
                QMessageBox.warning(self, "Deserialization Error", error_msg)
                return
        except Exception as e:
            error_msg = f"Exception during deserialization: {e}\n\nCheck console for details."
            logger.error("Exception in on_network_game_created during deserialization: %s", e)
            import traceback
            traceback.print_exc()
            QMessageBox.warning(self, "Deserialization Error", error_msg)
            return
        
        logger.debug("Game deserialized successfully, %d players", len(game.get_players()))
        
        # The game window takes over the connection (and a locally hosted server):
        # closing this lobby window must not disconnect or stop them.
        network_client = self.network_client
        network_thread = self.network_thread
        network_session_id = self.network_session_id
        local_server_process = self._local_server_process
        all_players_info = data.get('all_players', [])
        
        # Get QApplication instance
        from PyQt6.QtWidgets import QApplication
        app = QApplication.instance()
        if not app:
            logger.error("No QApplication instance found")
            return
        
        logger.debug("Creating MainWindow for networked game...")
        # Create new gameplay window BEFORE closing old one (to keep references alive)
        try:
            new_window = MainWindow()
            new_window.setWindowTitle("GoCommuter - Networked")
            new_window.setGeometry(100, 100, 800, 600)
            new_window.start_networked_game(
                game=game,
                assigned_player_id=assigned_player_id,
                network_client=network_client,
                network_thread=network_thread,
                network_session_id=network_session_id,
                all_players_info=all_players_info,
                ai_watch_enabled=bool(getattr(self, 'ai_watch_checkbox', None) and self.ai_watch_checkbox.isChecked()),
                rejoined=bool(data.get('rejoined')),
            )
            new_window._local_server_process = local_server_process
            logger.debug("Networked game window created successfully")
        except Exception as e:
            logger.error("Error creating networked game window: %s", e)
            import traceback
            traceback.print_exc()
            QMessageBox.warning(self, "Error", f"Failed to create game window: {str(e)}")
            return
        self._release_network_client()

        # Show new window
        new_window.show()
        new_window.raise_()
        new_window.activateWindow()
        logger.debug("New window shown")
        
        # Store reference to prevent garbage collection
        if not hasattr(app, '_network_windows'):
            app._network_windows = []
        app._network_windows.append(new_window)
        
        # Close current window AFTER new window is shown
        logger.debug("Closing old window...")
        self.close()
        
        logger.debug("Game window created for player %s", assigned_player_id)
    
    def on_network_game_state_received(self, data):
        """Handle game state update from server (called on GameLobbyWindow before game starts)"""
        game_state = data.get('game_state', {})
        game = self.network_client.deserialize_game_state(game_state)
        
        if game is not None and hasattr(self, 'operations') and self.operations:
            # Update local game state - this updates marketplace, players, lines, etc.
            self.operations.game = game
            game_map = game.get_map()
            if game_map and hasattr(self.operations, '_session_deleted_population_points') and self.operations._session_deleted_population_points:
                if not hasattr(game_map, '_deleted_population_points'):
                    game_map._deleted_population_points = set()
                game_map._deleted_population_points |= self.operations._session_deleted_population_points
                if hasattr(game_map, 'population') and game_map.population is not None:
                    for pt in self.operations._session_deleted_population_points:
                        game_map.population.pop(pt, None)
            
            # Update year display immediately
            if hasattr(self, 'year_display_label'):
                try:
                    self.year_display_label.setText(f"Year: {game.get_year()}")
                except:
                    pass
            
            # Refresh ALL displays to show updated marketplace stock, income controls, etc.
            self.refresh_all_displays()
            
            # Don't show popups for every game state update (too spammy)
            # The UI refresh is enough to show the changes
    
    def on_network_error(self, message):
        """Handle network error - re-enable connect so user can retry"""
        QMessageBox.warning(self, "Network Error", message)
        if hasattr(self, 'network_status_label'):
            self.network_status_label.setText(f"Status: Error - {message[:30]}")
        # Re-enable connect button so player can attempt to connect again
        if hasattr(self, 'connect_button'):
            self.connect_button.setEnabled(True)
        if hasattr(self, 'server_host_input'):
            self.server_host_input.setEnabled(True)
        if hasattr(self, 'server_port_spin'):
            self.server_port_spin.setEnabled(True)
    
    def on_network_player_joined(self, data):
        """Handle player joining"""
        player_name = data.get('player_name')
        total_players = data.get('total_players')
        QMessageBox.information(self, "Player Joined", f"{player_name} joined the game. Total players: {total_players}")
        # Update players tab
        self.update_players_tab()
    
    def rebuild_player_name_fields(self, count):
        """Override to sync player names with server after rebuilding"""
        super().rebuild_player_name_fields(count)
        # Re-setup sync for the new name fields
        if hasattr(self, '_setup_player_name_sync'):
            self._setup_player_name_sync()
        self._refresh_lobby_identity()

    def _our_pregame_seat(self):
        """This window's place in the lobby; None while not connected, or when a game is already
        running on the server (the server then picks a free company in it)."""
        client = getattr(self, 'network_client', None)
        if (getattr(self, 'is_network_mode', False) and client and getattr(client, 'connected_flag', False)
                and not self._lobby_game_running()):
            return self._lobby_position()
        return None

    def _lobby_game_running(self) -> bool:
        """A game is being played on the server: Start Game joins it."""
        return bool((getattr(self, '_lobby_players', None) or {}).get('game_running'))

    def setup_settings_sync(self):
        """Networked lobby: the setup goes to the server (and every window) when Apply is pressed
        (on_apply_settings_clicked), not as each setting is changed."""
        if not self.is_network_mode or not self.network_client or getattr(self, '_settings_sync_installed', False):
            return
        self._settings_sync_installed = True
        self._updating_from_server = False

    def _setup_player_name_sync(self):
        """(Names are sent with the rest of the setup when Apply is pressed.)"""

    def _lobby_human_seat_names(self) -> list:
        """The company names of the setup's human seats, in seat order."""
        try:
            names, settings, _w = self.collect_new_game_settings()
        except Exception:
            return []
        ai = set(settings.get('ai_player_indices') or [])
        return [n for i, n in enumerate(names) if i not in ai]

    def _lobby_position(self):
        """This window's place (1, 2, ...) among the players waiting in the lobby, or None."""
        sid = getattr(self, '_lobby_my_sid', None)
        clients = [c for c in (getattr(self, '_lobby_players', None) or {}).get('clients') or []
                   if not c.get('in_game')]
        for i, c in enumerate(clients, 1):
            if sid and c.get('sid') == sid:
                return i
        return None

    def _refresh_lobby_identity(self) -> None:
        """The lobby's 'You are Player N' line: the seat and company this window will play."""
        label = getattr(self, 'lobby_identity_label', None)
        if label is None:
            return
        try:
            client = getattr(self, 'network_client', None)
            connected = bool(getattr(self, 'is_network_mode', False) and client and getattr(client, 'connected_flag', False))
            position = self._lobby_position() if connected else None
            self._highlight_our_seat()
            if position is None:
                label.setVisible(False)
                return
            seats = self._lobby_human_seat_names()
            if self._lobby_game_running():
                text = "A game is already running on this server: press Start Game to join it."
            elif position <= len(seats):
                text = (f"You are Player {position}: you will play {seats[position - 1]} "
                        f"(human seat {position} of {len(seats)}).")
            else:
                text = (f"You are Player {position}, but the setup has only {len(seats)} human seat(s): "
                        "add a human player before starting.")
            label.setText(text)
            label.setVisible(True)
        except RuntimeError:
            pass

    def _send_applied_pregame(self) -> None:
        """Send the applied setup to the server, which shows it in every connected window."""
        if self.is_network_mode and self.network_client and self.network_client.connected_flag:
            self.network_client.update_setting('pregame', getattr(self, '_applied_pregame', None) or {})

    def _fit_seats_to_lobby(self) -> None:
        """Make sure the setup has a human seat for every player waiting in the lobby. The added
        seats count as applied: every window adds the same ones."""
        clients = (getattr(self, '_lobby_players', None) or {}).get('clients') or []
        waiting = sum(1 for c in clients if not c.get('in_game'))
        human = getattr(self, 'human_count_spin', None)
        total = getattr(self, 'player_count_spin', None)
        if human is None or total is None or waiting <= human.value():
            return
        pending = self._pregame_has_unapplied_changes()
        if waiting > total.value():
            total.setValue(min(total.maximum(), waiting))
        human.setValue(min(human.maximum(), waiting))
        if not pending:
            self._applied_pregame = self._pregame_settings_snapshot()
        else:
            applied = dict(getattr(self, '_applied_pregame', None) or {})
            for key, spin in (('human_count_spin', human), ('player_count_spin', total)):
                applied[key] = max(int(applied.get(key) or 0), min(spin.maximum(), waiting))
            self._applied_pregame = applied
        self._update_apply_status()

    def _show_lobby_players(self) -> None:
        """Fit the seats to the connected players and list who plays what."""
        if getattr(self, '_lobby_players', None):
            self.on_lobby_players(self._lobby_players)

    def on_lobby_players(self, data: dict) -> None:
        """The server's list of connected players (before a game starts too): show it in the
        setup's Players sub-tab, and make sure the setup has a human seat for each of them."""
        self._lobby_players = data or {}
        clients = list(self._lobby_players.get('clients') or [])
        my_sid = getattr(self.network_client, 'server_sid', None)
        self._lobby_my_sid = my_sid
        # (Seats first: the list below says which seat each player gets.)
        self._fit_seats_to_lobby()
        if hasattr(self, 'players_list_label') and not (getattr(self, 'operations', None) and self.operations.get_players()):
            seats = self._lobby_human_seat_names()
            rows = []
            waiting = [c for c in clients if not c.get('in_game')]
            for i, c in enumerate(waiting, 1):
                you = " (you)" if my_sid and c.get('sid') == my_sid else ""
                company = (" — can join the running game" if self._lobby_game_running()
                           else f" — plays {seats[i - 1]}" if i - 1 < len(seats) else " — no free human seat")
                rows.append(f"{i}. Player {i}{you}{company}")
            busy = sum(1 for c in clients if c.get('in_game'))
            if busy:
                rows.append(f"({busy} more connected, playing a game already)")
            self.players_list_label.setText(
                f"{len(clients)} player(s) connected to the server:\n\n" + "\n".join(rows) if clients
                else "No players connected to the server.")
        self._refresh_lobby_identity()

    def _send_setting_update(self, setting_name: str, value):
        """Send setting update to server"""
        if self.network_client and self.network_client.connected_flag:
            self.network_client.update_setting(setting_name, value)
    
    def _send_player_name_update(self, index: int, name: str):
        """Send player name update to server"""
        if self.network_client and self.network_client.connected_flag:
            # Get current player names
            if hasattr(self, 'name_edits'):
                player_names = []
                for edit in self.name_edits:
                    if edit:
                        player_names.append(edit.text().strip() if edit.text().strip() else f"Player{len(player_names) + 1}")
                    else:
                        player_names.append(f"Player{len(player_names) + 1}")
                # Update the specific name
                if index < len(player_names):
                    player_names[index] = name.strip() if name.strip() else f"Player{index + 1}"
                self.network_client.update_setting('player_names', player_names)
    
    def _push_local_settings_to_server(self):
        """Send this window's applied lobby setup to the server (the first client to connect sets it)."""
        self._send_applied_pregame()

    def on_settings_updated(self, data: dict):
        """Handle settings update from server. On connecting, while no client has changed the
        server's settings yet (``_customized`` False), keep this window's setup and send it to
        the server instead of resetting it to the server's defaults."""
        if isinstance(data, dict) and data.get('_customized') is False:
            self._push_local_settings_to_server()
            return
        if isinstance(data, dict) and isinstance(data.get('pregame'), dict) and data['pregame']:
            # A setup applied in some window (this one included): show and apply it here.
            self._updating_from_server = True
            try:
                self._apply_pregame_snapshot(data['pregame'])
                self._applied_pregame = self._pregame_settings_snapshot()
                self._update_apply_status()
            finally:
                self._updating_from_server = False
            # (The setup may come from before some of the connected players joined.)
            self._show_lobby_players()
            return
        self._updating_from_server = True
        try:
            if 'map_width' in data and hasattr(self, 'map_width_spin'):
                self.map_width_spin.setValue(data['map_width'])
            if 'map_height' in data and hasattr(self, 'map_height_spin'):
                self.map_height_spin.setValue(data['map_height'])
            if 'player_count' in data and hasattr(self, 'player_count_spin'):
                self.player_count_spin.setValue(data['player_count'])
            if 'starting_money' in data and hasattr(self, 'starting_money_spin'):
                self.starting_money_spin.setValue(data['starting_money'])
            if 'worker_replenishment_rate' in data and hasattr(self, 'replenishment_rate_spin'):
                self.replenishment_rate_spin.setValue(data['worker_replenishment_rate'])
            if 'player_names' in data and hasattr(self, 'name_edits'):
                player_names = data['player_names']
                # Update name fields
                for i, name in enumerate(player_names):
                    if i < len(self.name_edits) and self.name_edits[i]:
                        self.name_edits[i].setText(name)
                # Re-setup sync after updating names
                self._setup_player_name_sync()
        finally:
            self._updating_from_server = False
    
    def refresh_all_displays(self):
        """Refresh all UI displays after game state update. Uses same logic as PC version."""
        super().refresh_all_displays()  # DisplayMapInfo, marketplace, construction, status bar, government, lines, etc.
        self.update_players_tab()  # Networked-specific: sync player names with server



def _hide_other_player_controls_after(method):
    """Wrap a MainWindow display method so other players' tabs never show controls."""
    import functools

    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        result = method(self, *args, **kwargs)
        try:
            batching = getattr(self, '_strip_controls_batch', 0)
        except RuntimeError:   # a window whose Qt part was never set up (tests)
            batching = 0
        if batching:
            return result  # (refresh_all_displays hides them once when it is done)
        try:
            self._strip_other_player_controls()
        except Exception:
            logger.debug("could not hide other-player controls", exc_info=True)
        return result
    return wrapper


def _when_not_clicking(method):
    """Wrap a MainWindow method that makes an Assets list: while the player is clicking it waits until
    there was no click for ASSETS_REFRESH_QUIET_SECONDS, so the list does not change under the mouse. A
    list never made yet, or asked for with _refresh_assets_now, is made at once."""
    import functools
    name = method.__name__

    @functools.wraps(method)
    def wrapper(self, player=None):
        try:
            watcher = _click_watcher()
            if player is None:
                player = self.operations.get_current_player(self.current_player_index)
            player_id = self.operations.get_player_id(player) if player is not None else None
            tabs = self.player_tabs_dict.get(player_id)
        except (AttributeError, RuntimeError):   # (no game or window yet)
            return method(self, player)
        if not isinstance(tabs, dict):
            return method(self, player)
        waiting = self.__dict__.setdefault('_assets_waiting', {})
        made = tabs.setdefault('assets_lists_made', set())
        if (watcher is not None and name in made and not getattr(self, '_assets_refresh_now', False)
                and (wait := watcher.seconds_to_wait()) > 0):
            waiting[(player_id, name)] = True
            timer = getattr(self, '_assets_timer', None)
            if timer is None:
                timer = self._assets_timer = QTimer(self)
                timer.setSingleShot(True)
                timer.timeout.connect(self._refresh_waiting_assets)
            if not timer.isActive():
                timer.start(int(wait * 1000) + 20)
            return None
        waiting.pop((player_id, name), None)
        made.add(name)
        scroll = tabs.get({'DisplayLinesControls': 'lines_scroll', 'DisplayWorkersControls': 'workers_scroll'}.get(
            name, 'rolling_stock_scroll'))
        if scroll is not None:
            try:
                _keep_scroll_place(scroll)
            except RuntimeError:   # (the tab was closed)
                pass
        return method(self, player)
    return wrapper


for _name in ('DisplayLinesControls', 'DisplayWorkersControls', 'DisplayRollingStockInfo', 'DisplayRailcarsInfo'):
    setattr(MainWindow, _name, _when_not_clicking(getattr(MainWindow, _name)))


for _name in (
    'DisplayLinesControls', 'DisplayWorkersControls', 'DisplayRollingStockInfo',
    'DisplayGovernmentInfo', 'DisplayLawInfo', 'refresh_construction_tab',
    'DisplayMarketplaceInfo', 'DisplayFinanceTab',
):
    setattr(MainWindow, _name, _hide_other_player_controls_after(getattr(MainWindow, _name)))
del _name


if __name__ == "__main__":
    from PyQt6.QtWidgets import QApplication
    
    use_xwayland_on_wayland()
    app = QApplication(sys.argv)
    
    dialog = GameModeDialog()
    if dialog.exec() == QDialog.DialogCode.Accepted:
        if dialog.choice == 'local':
            window = MainWindow()
            window.show()
        elif dialog.choice == 'network':
            window = NetworkedMainWindow(network_mode=True)
            window.show()
        else:
            sys.exit(0)
    else:
        sys.exit(0)
    
    sys.exit(app.exec())


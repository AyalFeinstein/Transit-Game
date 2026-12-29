"""Keeps the game's memory from piling up in long games (Linux with glibc; does nothing elsewhere).

AI turns, year ends and forecasts each run on a new thread, and glibc gives threads memory pools of
their own that hold on to what was freed: hundreds of megabytes a game year. So the game uses
few pools (``few_pools``, at start) and hands freed memory back after each (``give_back``).
"""
import ctypes
import sys

_M_ARENA_MAX = -8            # (glibc's malloc.h)
_POOLS = 2


def _libc():
    if not sys.platform.startswith('linux'):
        return None
    try:
        return ctypes.CDLL('libc.so.6')
    except OSError:
        return None


def few_pools() -> None:
    """Call before any thread starts."""
    try:
        _libc().mallopt(_M_ARENA_MAX, _POOLS)
    except AttributeError:
        pass


def give_back() -> None:
    """Hand freed memory back to the system (takes a fraction of a second)."""
    try:
        _libc().malloc_trim(0)
    except AttributeError:
        pass

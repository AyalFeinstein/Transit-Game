"""The AI turn clock: it measures work done, not how fast the work is done.

Every limit on an AI company's searches (ai.AI_CLOCK_REAL_SECONDS) is a time on this clock. A piece
of work that has become quicker (matrices instead of loops) still counts for its usual time (``count``):
the searches then look at as many places, routes and stops as ever, and the turn is over sooner
instead of searching longer. Work that takes longer than usual counts for what it took, so a slow
computer never waits much longer than the limits.
"""
from __future__ import annotations

import time

_saved = 0.0      # seconds the quicker work saved so far


def now() -> float:
    """The clock's time in seconds (only differences mean something)."""
    return time.monotonic() + _saved


def count(started: float, usual: float) -> None:
    """The work since ``started`` (a ``now()``) counts as ``usual`` seconds, or what it took if longer
    (work inside it that was counted itself is part of it)."""
    global _saved
    _saved += max(0.0, float(usual) - (now() - started))

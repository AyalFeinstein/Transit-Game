"""Duplicate lines: several lines that run on the same track (Operations.duplicate_line).

A duplicate has its own name, stations, timetable, fare and vehicles, but no track of its own: all
lines with the same ``track_group`` run on one set of track. So the group pays the upkeep of each
stretch once (split between the lines that use it), a stretch is worth a scrap refund only once
its last line goes, and damage to it, or its repair, counts for all of them.
"""
import math

import numpy as np

_SAMPLES = (0.1, 0.3, 0.5, 0.7, 0.9)   # (places along an edge looked at when it is not another line's edge too)
_TOLERANCE = 1e-3


def track_group(line):
    return getattr(line, 'track_group', None)


def sharing_lines(game_map, line) -> list:
    """The other lines on the map that run on this line's track."""
    group = track_group(line)
    if group is None or game_map is None:
        return []
    return [other for name, other in (game_map.get_lines_by_name() or {}).items()
            if other is not line and name != line.name and track_group(other) == group]


def _points(route) -> list:
    return [(round(float(p[0]), 6), round(float(p[1]), 6)) for p in route or []]


def _on_route(places: np.ndarray, route: list) -> np.ndarray:
    """Which of ``places`` lie on the polyline ``route``."""
    out = np.zeros(len(places), dtype=bool)
    if len(route) < 2:
        return out
    pts = np.asarray(route, dtype=np.float64)
    a, d = pts[:-1], np.diff(pts, axis=0)
    length2 = np.maximum((d * d).sum(axis=1), 1e-18)
    for at in range(0, len(places), 256):
        rel = places[at:at + 256, None, :] - a[None]
        t = np.clip((rel * d[None]).sum(axis=2) / length2[None], 0.0, 1.0)
        off = rel - t[..., None] * d[None]
        out[at:at + 256] = (np.hypot(off[..., 0], off[..., 1]) <= _TOLERANCE).any(axis=1)
    return out


def edge_shares(route, others: list) -> tuple:
    """For each edge of ``route``: (this line's part of its upkeep, the part of it no other of the
    lines ``others`` uses), both 0-1."""
    pts = _points(route)
    n = max(0, len(pts) - 1)
    users = np.ones((n, len(_SAMPLES)))
    for other in others:
        track = _points(other.get_route())
        edges = {frozenset(e) for e in zip(track, track[1:])}
        same = np.array([frozenset(e) in edges for e in zip(pts, pts[1:])], dtype=bool)
        users[same] += 1
        rest = np.flatnonzero(~same)
        if rest.size:
            p = np.asarray(pts, dtype=np.float64)
            t = np.asarray(_SAMPLES)[None, :, None]
            places = p[rest][:, None, :] * (1 - t) + p[rest + 1][:, None, :] * t
            users[rest] += _on_route(places.reshape(-1, 2), track).reshape(rest.size, len(_SAMPLES))
    return (1.0 / users).mean(axis=1), (users <= 1).mean(axis=1)


def refresh_upkeep_shares(game_map, line) -> None:
    """Work out the line's part of each edge's upkeep (Line.track_upkeep_factor); None: all its own."""
    others = sharing_lines(game_map, line)
    if not others:
        if getattr(line, '_track_shares', None) is not None:
            line._track_shares = line._track_shares_key = None
        return
    key = tuple((o.name, len(o.route or []), tuple((o.route or [()])[0]), tuple((o.route or [()])[-1]))
                for o in [line, *others])
    if getattr(line, '_track_shares_key', None) != key:
        line._track_shares = [float(x) for x in edge_shares(line.get_route(), others)[0]]
        line._track_shares_key = key


def average_upkeep_share(line) -> float:
    """The line's part of its track's upkeep, by length (after refresh_upkeep_shares)."""
    shares = getattr(line, '_track_shares', None)
    return 1.0 if not shares else _by_length(line.get_route(), shares)


def unshared_part(game_map, line, route=None) -> float:
    """The part of the line's track (or of the stretch ``route`` of it), by length, that no other
    line runs on: all that can be scrapped for money."""
    others = sharing_lines(game_map, line)
    route = line.get_route() if route is None else route
    return 1.0 if not others else _by_length(route, edge_shares(route, others)[1])


def _by_length(route, parts) -> float:
    lengths = [math.hypot(float(b[0]) - float(a[0]), float(b[1]) - float(a[1])) for a, b in zip(route, route[1:])]
    total = sum(lengths)
    if total <= 0 or len(lengths) != len(parts):
        return 1.0
    return float(sum(n * s for n, s in zip(lengths, parts)) / total)


def crossing_users(game_map, line, x: float, y: float) -> int:
    """How many lines (this one included) run on the track at a street crossing."""
    place = np.array([[float(x), float(y)]])
    return 1 + sum(bool(_on_route(place, _points(o.get_route()))[0]) for o in sharing_lines(game_map, line))


def covered_by(route, line) -> bool:
    """True when every edge of ``route`` lies on ``line``'s track."""
    return len(route or []) >= 2 and not edge_shares(route, [line])[1].any()

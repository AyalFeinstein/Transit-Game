"""The National Congress's districts: every seat but the leader's represents a part of the map.

The map is divided into rectangles with about the same number of people each (small ones in the city,
large ones in the country). A representative leans slightly toward the companies that serve the
district (game_presets.DISTRICT_*). The districts are kept on the government (saved with the game)
and drawn again after an election once the largest has outgrown the others.
"""
import numpy as np


def _cells(game_map) -> np.ndarray:
    """(x, y, people) of every populated map cell; a cell reaches half a unit each way."""
    return np.array([(float(x), float(y), float(pop)) for (x, y), pop in
                     (getattr(game_map, 'population', None) or {}).items() if pop > 0]).reshape(-1, 3)


def _people_in(cells: np.ndarray, box: tuple) -> np.ndarray:
    """People of each cell inside the box (its population spread evenly over it)."""
    x0, y0, x1, y1 = box
    wide = np.clip(np.minimum(cells[:, 0] + 0.5, x1) - np.maximum(cells[:, 0] - 0.5, x0), 0.0, 1.0)
    high = np.clip(np.minimum(cells[:, 1] + 0.5, y1) - np.maximum(cells[:, 1] - 0.5, y0), 0.0, 1.0)
    return cells[:, 2] * wide * high


def draw_districts(game_map, count: int) -> list:
    """``count`` boxes (x0, y0, x1, y1) that cover the map with about equal numbers of people."""
    cells = _cells(game_map)
    width, height = (float(getattr(game_map, side, 0) or 0) for side in ('width', 'height'))
    if len(cells):
        width, height = max(width, cells[:, 0].max()), max(height, cells[:, 1].max())
    out = []

    def split(box, cells, n):
        if n <= 1:
            out.append(tuple(round(v, 4) for v in box))
            return
        x0, y0, x1, y1 = box
        axis = 0 if x1 - x0 >= y1 - y0 else 1
        low, high = box[axis], box[axis + 2]
        first = n // 2
        people = _people_in(cells, box) if len(cells) else np.zeros(0)
        cells, people = cells[people > 0], people[people > 0]
        a, b = low, high
        if people.sum() > 0:
            starts, ends = np.maximum(cells[:, axis] - 0.5, low), np.minimum(cells[:, axis] + 0.5, high)
            goal = people.sum() * first / n
            for _ in range(40):
                cut = (a + b) / 2
                before = (people * np.clip((cut - starts) / (ends - starts), 0.0, 1.0)).sum()
                a, b = (cut, b) if before < goal else (a, cut)
        cut = (a + b) / 2 if people.sum() > 0 else low + (high - low) * first / n
        split((x0, y0, cut, y1) if axis == 0 else (x0, y0, x1, cut), cells, first)
        split((cut, y0, x1, y1) if axis == 0 else (x0, cut, x1, y1), cells, n - first)

    split((-0.5, -0.5, width + 0.5, height + 0.5), cells, int(count))
    return out


def district_of(boxes: list, x: float, y: float) -> int | None:
    """Index of the district a point lies in (None off the map)."""
    for i, (x0, y0, x1, y1) in enumerate(boxes):
        if x0 <= x < x1 and y0 <= y < y1:
            return i
    return None


def uneven(game_map, boxes: list) -> float:
    """People in the largest district, as a multiple of the average one's."""
    cells = _cells(game_map)
    people = [float(_people_in(cells, box).sum()) for box in boxes] if len(cells) else []
    return max(people) / (sum(people) / len(people)) if sum(people) > 0 else 1.0


def district_name(game_map, box: tuple) -> str:
    """The neighbourhood or town where the district's people are centred ('' when unnamed)."""
    from geo_naming import neighborhood_at
    cells = _cells(game_map)
    x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    people = _people_in(cells, box) if len(cells) else np.zeros(0)
    if people.sum() > 0:
        here = cells[people > 0]
        # The middle of each cell's part inside the district.
        cx = (np.maximum(here[:, 0] - 0.5, box[0]) + np.minimum(here[:, 0] + 0.5, box[2])) / 2
        cy = (np.maximum(here[:, 1] - 0.5, box[1]) + np.minimum(here[:, 1] + 0.5, box[3])) / 2
        weights = people[people > 0]
        x, y = float((cx * weights).sum() / weights.sum()), float((cy * weights).sum() / weights.sum())
        near = int(np.argmin((cx - x) ** 2 + (cy - y) ** 2))
        name = neighborhood_at(game_map, x, y)
        return name or neighborhood_at(game_map, float(cx[near]), float(cy[near]))
    return neighborhood_at(game_map, x, y)

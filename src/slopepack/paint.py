"""Ground paint: a sparse class raster on a global 0.10 m lattice (spec §6.5, M5-03).

Cell (i, j) covers [i*h, (i+1)*h) x [j*h, (j+1)*h) in EPSG:2955 metres, so its centre is
((i + 0.5) * h, (j + 0.5) * h). The lattice needs no extent. A document keeps the raster as sorted
runs [j, i0, n, class_index] and the SHA-256 of their canonical JSON. A brush stroke marks every
cell whose centre is within `radius_m` of the stroke's polyline. Paint is a design layer: it never
changes the measured ground. The same arithmetic, in the same order, is in
viewer/src/yard/doc/paint.ts; the parity fixture tests/fixtures/yard/ops/paint.json holds the bytes.
"""

import hashlib
import math

import numpy as np

from slopepack.canonical import canonical_json

CELL_M = 0.1
CLASSES = ("lawn", "mulch", "gravel", "pavers", "flagstone", "soil")
MAX_EVALUATIONS = 1_000_000  # cell centres tested per stroke, all segments; bigger is refused
MAX_RUNS = 200_000  # runs in one raster
MAX_COORD_M = 10_000_000.0  # stroke points lie in 0..1e7 (EPSG:2955 northings reach 1e7)

Cells = dict[tuple[int, int], int]  # (i, j) -> class index


class PaintRefused(ValueError):
    """The stroke cannot be painted."""


def decode(runs: list[list[int]]) -> Cells:
    cells: Cells = {}
    for j, i0, n, c in runs:
        for i in range(i0, i0 + n):
            cells[(i, j)] = c
    return cells


def encode(cells: Cells) -> list[list[int]]:
    runs: list[list[int]] = []
    for i, j in sorted(cells, key=lambda ij: (ij[1], ij[0])):
        c = cells[(i, j)]
        last = runs[-1] if runs else None
        if last and last[0] == j and last[3] == c and last[1] + last[2] == i:
            last[2] += 1
        else:
            runs.append([j, i, 1, c])
    return runs


def raster_sha256(runs: list[list[int]]) -> str:
    return hashlib.sha256(canonical_json(runs).encode("utf-8")).hexdigest()


def classes_present(cells: Cells) -> list[str]:
    used = set(cells.values())
    return [name for k, name in enumerate(CLASSES) if k in used]


def _segment_cells(
    a: tuple[float, float], b: tuple[float, float], r: float, budget: int
) -> tuple[set[tuple[int, int]], int]:
    """Cells whose centre is within r of segment a-b. Operation order mirrors paint.ts."""
    h = CELL_M
    i0, i1 = math.floor((min(a[0], b[0]) - r) / h) - 1, math.floor((max(a[0], b[0]) + r) / h) + 1
    j0, j1 = math.floor((min(a[1], b[1]) - r) / h) - 1, math.floor((max(a[1], b[1]) + r) / h) + 1
    spent = (i1 - i0 + 1) * (j1 - j0 + 1)
    if spent > budget:
        raise PaintRefused(
            "That stroke covers too much ground at once. Paint it in several strokes."
        )
    ii, jj = np.meshgrid(np.arange(i0, i1 + 1), np.arange(j0, j1 + 1), indexing="ij")
    cx = (ii + 0.5) * h
    cy = (jj + 0.5) * h
    dx, dy = b[0] - a[0], b[1] - a[1]
    len2 = dx * dx + dy * dy
    if len2 > 0:
        t = np.clip(((cx - a[0]) * dx + (cy - a[1]) * dy) / len2, 0.0, 1.0)
    else:
        t = np.zeros_like(cx)
    px = a[0] + t * dx
    py = a[1] + t * dy
    inside = ((cx - px) * (cx - px) + (cy - py) * (cy - py)) <= r * r
    return {(int(i), int(j)) for i, j in zip(ii[inside], jj[inside], strict=True)}, spent


def _ring_cells(ring: list[tuple[float, float]]) -> tuple[set[tuple[int, int]], int]:
    """Cells whose centre is inside the ring (even-odd, half-open). Mirrors paint.ts."""
    h = CELL_M
    i0 = math.floor(min(p[0] for p in ring) / h) - 1
    i1 = math.floor(max(p[0] for p in ring) / h) + 1
    j0 = math.floor(min(p[1] for p in ring) / h) - 1
    j1 = math.floor(max(p[1] for p in ring) / h) + 1
    spent = (i1 - i0 + 1) * (j1 - j0 + 1) + (j1 - j0 + 1) * len(ring)  # cells + row x edge tests
    if spent > MAX_EVALUATIONS:
        raise PaintRefused("That shape covers too much ground at once. Fill it in parts.")
    found: set[tuple[int, int]] = set()
    edges = list(zip(ring, ring[1:] + ring[:1], strict=True))
    for j in range(j0, j1 + 1):
        cy = (j + 0.5) * h
        crossings = []
        for (px, py), (qx, qy) in edges:
            if (py > cy) != (qy > cy):
                crossings.append(px + (cy - py) * (qx - px) / (qy - py))
        crossings.sort()
        for k in range(0, len(crossings) - 1, 2):
            # cell i is inside when crossings[k] <= centre < crossings[k+1]
            lo = math.ceil(crossings[k] / h - 0.5)
            hi = math.ceil(crossings[k + 1] / h - 0.5) - 1
            for i in range(lo - 1, hi + 2):
                cx = (i + 0.5) * h
                if crossings[k] <= cx < crossings[k + 1]:
                    found.add((i, j))
    return found, spent


def paint_stroke(
    paint: dict | None,
    points: list[list[float]],
    radius_m: float,
    paint_class: str,
    mode: str = "brush",
) -> dict | None:
    """The document's `paint` value after one stroke (None when nothing is painted at all)."""
    if paint_class not in CLASSES:
        raise PaintRefused(
            f"`{paint_class}` is not a paint class; use one of {', '.join(CLASSES)}."
        )
    if mode not in ("brush", "fill"):
        raise PaintRefused(f"`{mode}` is not a paint mode; use brush or fill.")
    if not all(0.0 <= float(v) <= MAX_COORD_M for p in points for v in p[:2]):
        raise PaintRefused("Stroke points must be EPSG:2955 metres (0 to 10,000,000).")
    cells = decode(paint["runs"]) if paint else {}
    marked: set[tuple[int, int]] = set()
    pts = [(float(p[0]), float(p[1])) for p in points]
    budget = MAX_EVALUATIONS
    if mode == "fill":
        if len(pts) < 3:
            raise PaintRefused("A fill needs a ring of at least 3 points.")
        ring_found, ring_spent = _ring_cells(pts)
        marked |= ring_found
        budget -= ring_spent
        pairs = list(zip(pts, pts[1:] + pts[:1], strict=True))
    else:
        pairs = list(zip(pts, pts[1:] or pts, strict=False))
    for a, b in pairs:
        found, spent = _segment_cells(a, b, radius_m, budget)
        marked |= found
        budget -= spent
    for cell in marked:
        cells[cell] = CLASSES.index(paint_class)
    if not cells:
        return None
    runs = encode(cells)
    if len(runs) > MAX_RUNS:
        raise PaintRefused("The paint is too detailed to store. Paint in broader strokes.")
    return {
        "raster_sha256": raster_sha256(runs),
        "classes": classes_present(cells),
        "cell_m": CELL_M,
        "runs": runs,
    }

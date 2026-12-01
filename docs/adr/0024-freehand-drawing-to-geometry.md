# 0024. Freehand drawing to geometry

Status: accepted (owner decision, 2026-11-30). Code in P3.

## Context

The homeowner draws on the 3D terrain with a pen or mouse. The stroke is noisy, may not
close, and is rarely square to the house. The engine needs clean projected geometry, and
the user must see every change made to their stroke.

## Decision

Raycasting runs in the viewer, which uses float32 relative to a local origin. Every other
step runs on EPSG:2955 doubles. Pipeline, in this order:

1. **Raycast to terrain** (viewer, float32). Each pointer sample casts a ray to the accepted
   ground. A miss drops the sample. A stroke with fewer than 3 hits is rejected.
2. **Convert to EPSG:2955 doubles** with the pack origin (ADR 0016). All later steps use
   doubles.
3. **Simplify** with Douglas-Peucker at 0.10 m.
4. **Close** a stroke whose end is within 0.5 m of its start. A larger gap stays open and is a
   line (for a fence), not a polygon.
5. **Square** to the house direction: when an edge is within 7.5 degrees of the house's main
   edge direction (or its perpendicular), rotate that edge to match.
6. **Snap** vertices to a 0.25 m grid in a house-aligned frame. The frame has its origin at a
   house corner and its x axis along the main edge. Snapping in the ENU frame would undo the
   squaring and could change a 4 m by 6 m rectangle, so it is not allowed. After snapping,
   convert back to EPSG:2955.

The report lists every correction applied: points dropped, simplify tolerance, closed or
not, each edge rotated and by how many degrees, snap distance maximum. Studio shows the
report and lets the user undo the cleanup and keep the raw stroke. The drawn shape then
goes through the same validators as any other geometry.

## Consequences

- Clean geometry is a function of the stroke and these five constants. No hidden model.
- The user sees what was changed. A change over 0.25 m anywhere is flagged.

## Test that would catch a wrong assumption

P3 tests use a synthetic noisy rectangle on a plane with an exact answer: a stroke around
a 4 m by 6 m rectangle with 3 cm noise and a 0.3 m gap, rotated 5 degrees from the house
direction, must return the exact 4 m by 6 m polygon, square to the house, in a house frame that is itself rotated 20 degrees from ENU (this is the case that ENU snapping would break). A stroke rotated 10
degrees must not be squared. A 0.6 m gap must stay open.

## Implementation notes (P3, 2026-12-01)

What the code does where this ADR left a choice (`src/slopepack/drawing.py`, `src/slopepack/studio/drawing.py`):

- **Attach is a sixth step, after the grid.** Corners within `ATTACH_M` (0.20 m, assumed) of the lot line, a house wall or another object in the same option move onto that line. It runs last and only moves a corner that is not already on the line. The report names what each corner attached to. A move that would make the shape cross itself is skipped.
- **House frame.** The largest footprint's longest edge sets the x axis (heading mod 180); the origin is the footprint corner with the smallest (x, y) in that frame. With no footprint nothing is squared, and the grid is a north-aligned grid with its origin at (0, 0); the report says so.
- **Closing.** A ring is closed when the end is within 0.5 m of the start; the pen's start point is not kept just because it was the start (the ring is simplified from its two farthest points), so a stroke begun mid-edge does not leave a stray corner. A fence (a line) is never closed.
- **Squaring** turns each edge about its own midpoint, then each corner is where the two turned edges meet. The report gives each edge's turn in degrees and the largest corner move.
- **The 7.5 degree and 0.5 m limits are inclusive** (with 1e-6 degree slack for coordinate rounding at 5.6 million metres).
- **Flags.** A step that moves a point more than 0.25 m, or a cleaned shape more than 0.25 m from the raw stroke (largest distance from any raw point to the result), is flagged in words. A closing gap is reported with its size but is not a point move, so it is not flagged by itself.
- **Raw stroke.** "Keep my stroke" keeps every point and only closes it. The server always cleans the raw stroke itself (`POST /drawings/preview`, then `POST /objects/drawn`); it never takes a cleaned shape from the browser.
- **Sizes.** `length_m` and `width_m` of a drawn deck, pergola or planting bed (and `diameter_m` of a fire pit, its larger east-west or north-south extent, which is what P2's footprint check compares) come from the drawn shape's bounding rectangle and are marked `user-set`. Every other param stays a named default. The object's provenance `method` holds the headline and every correction with its size.
- **No patio kind.** ADR 0023 fixes five kinds; a patio is not one of them, so "what is it" offers deck, pergola, fire pit and planting for a closed shape and fence for an open one. A patio kind needs an ADR 0023 change first.
- **Precision.** The viewer sends projected metres as JavaScript numbers (doubles). `minimum_rotated_rectangle` in GEOS lost about 0.4 mm on 5.6 million northings, so the bounding rectangle is computed in Python on offsets from the centroid.
- **Overshoot.** A pen that runs on past where it began would close back over its own first or last edge. While the start lies within 0.10 m of the stroke's last segment, that last point is dropped (at most 4 points); the report says how many.
- **Limits.** A stroke longer than 500 m, or with any point more than 100 m outside the lot's bounds, is refused (assumed limits, so a stray stroke cannot become a large job). The City's parcel and footprints are MultiPolygon; the code reads those.
- **The report measures both ways.** `total_change_m` is the larger of: the farthest raw point from the result, and the farthest result point from the raw stroke. Known limit: when two neighbouring edges are both turned to the same axis and a bump of 0.10 m or more is kept between them, the bump's corner keeps its place and the report still counts those edges as turned.
- **Bounding rectangle.** A drawn deck, pergola or planting bed's `length_m` and `width_m` are those of its bounding rectangle, so an L-shaped deck shows the size of the rectangle around it; its footprint area (an engine value) is the real area.

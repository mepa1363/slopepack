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

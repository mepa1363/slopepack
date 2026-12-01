# 0024. Freehand drawing to geometry

Status: accepted (owner decision, 2026-11-30). Code in P3.

## Context

The homeowner draws on the 3D terrain with a pen or mouse. The stroke is noisy, may not
close, and is rarely square to the house. The engine needs clean projected geometry, and
the user must see every change made to their stroke.

## Decision

Pipeline, in this order, all in double precision EPSG:2955:

1. **Raycast to terrain.** Each pointer sample casts a ray to the accepted ground. A miss
   drops the sample. A stroke with fewer than 3 hits is rejected.
2. **Simplify** with Douglas-Peucker at 0.10 m.
3. **Close** a stroke whose end is within 0.5 m of its start. A larger gap stays open and
   is a line (for a fence), not a polygon.
4. **Square** to the house direction: when an edge is within 7.5 degrees of the house's
   dominant edge direction (or its perpendicular), rotate that edge to match.
5. **Snap** vertices to a 0.25 m grid in the local frame.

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
direction, must return the exact 4 m by 6 m square-to-house polygon. A stroke rotated 10
degrees must not be squared. A 0.6 m gap must stay open.

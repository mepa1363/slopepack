# 0022. House and tree heights from the federal surface pair

Status: accepted (owner decision, 2026-11-30). No code in P0.

## Context

A 3D backyard needs the house and trees. The City footprint gives the house outline but no
height. The federal HRDEM publishes a DSM (top of roofs and canopy) and a DTM (bare
ground). The current `acquire_surfaces` refuses any lot whose accepted ground is not
HRDEM (`paired surface acquisition needs an accepted federal HRDEM ground source`). The
owner's lot uses the City 20 cm DEM as ground, so it cannot get heights today.

## Decision

- **Height above ground = DSM minus DTM, both from the same federal pair.** Both rasters
  come from one acquisition project, so shared vertical bias cancels in the difference.
  CGVD2013 applies to both. No datum mixing: the difference is a height, not an elevation.
- **Take the pair as an independent observation bundle** and apply it as a HEIGHT over the
  lot's accepted ground. A lot whose ground is the City 20 cm DEM can then still get
  heights. The 3D top of a house is the accepted ground plus the height.
- **Status `inferred`.** `sigma_v_m` is stated. Basis: 1 m cells, the acquisition date, and
  the fact that a footprint is a roofline, not a wall, so edge cells mix roof and ground.
  The numeric sigma is set in P1 from the spike below and recorded in the provenance
  record. It is never silent.
- **Eave = p25, ridge = p95 of height inside the footprint.** Report the p50 and the max
  as context only.
- **Tree candidates = local maxima of height above 2 m, outside the footprint.** They are
  candidates, not a tree inventory. The user confirms or removes each one.
- **Data can be stale.** The federal data here is from 2020. The City terrain is from
  2022-24. A new house, a removed tree or a grown tree makes a height wrong. Show the
  acquisition date next to every height.
- **P1 must change the coupling** in `acquire_surfaces` so that a non-HRDEM ground source
  is allowed when the bundle is applied as a height. This ADR does not change code.

## Evidence (spike on the owner's lot, private; recorded here without the address)

- Dataset: `NRCAN-Calgary_West_utm11_2020-1m`, acquired 2020-10-08.
- Paired cells: 1234. Missing cells: 0.
- Roof footprint: 307 cells. Height p25 5.89 m, p50 7.14 m, p95 9.64 m, max 10.0 m.
- Outside the footprint, 667 of 1201 cells exceed 2 m (trees and fences mixed).

## Consequences

- House massing and trees can show in P1 on lots with City ground.
- A tree candidate count of this size shows the 2 m rule alone is too coarse for fences
  and shrubs. P1 must look at local maxima, not only the threshold.
- Heights are `inferred` forever unless a scan or a tape measure raises them to
  `user-confirmed` or `measured`.

## Test that would catch a wrong assumption

P1 adds a synthetic pair with an exact answer: a 6 m by 8 m box 7 m tall on a plane, with
the DSM on a different offset than a City ground. The test expects eave and ridge to match
within one cell and expects the pair offset to cancel. A second test builds a lot with
City ground and expects heights, not a refusal. The datum test still refuses an input in a
different vertical datum.

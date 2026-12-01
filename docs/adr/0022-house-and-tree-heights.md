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
- **Status `inferred`, with a stated sigma.** The bundle is a difference of two rasters, so
  `sigma_v_m = sqrt(2) x vertical_accuracy_m` (the bundle field), plus an edge-mixing term for
  cells that straddle a roofline (a footprint is a roofline, not a wall). `sigma_from` stays
  `assumed` until a tape or scan check measures a height. The spike bundle had
  `vertical_accuracy_m: null`. When it is null, P1 must read the figure from the product
  metadata and record where it came from. It must not invent a number. If none exists, heights
  are `unknown`, not shown with a guessed sigma. The edge-mixing term is a named constant with
  a comment, set in P1 and listed here as an open decision.
- **Lower roof height = p25, upper roof height = p95 of height inside the footprint.** Do not
  call them eave and ridge. On a gable roof, heights run evenly from eave to ridge, so p25 sits
  about a quarter of the rise above the eave, and p95 is slightly under the ridge. The screen
  labels them "lower roof" and "upper roof". The p50 and the max are context only.
- **Tree candidates = local maxima of height above 2 m, outside the footprint.** They are
  candidates, not a tree inventory. The user confirms or removes each one.
- **Data can be stale.** The federal data here is from 2020. The City terrain is from
  2022-24. A new house, a removed tree or a grown tree makes a height wrong. Show the
  acquisition date next to every height.
- **P1 must change the coupling** in `acquire_surfaces` so that a non-HRDEM ground source
  is allowed when the bundle is applied as a height. This ADR does not change code.

## Evidence (spike on the owner's lot, private; recorded here without the address)

Re-checked on 2026-11-30 against the spike bundle (`observations.json`, `height.tif`,
`site.json`). All counts are cells of the accepted 1 m grid in EPSG:2955. The bundle
bilinear-resamples the native 1 m federal windows (EPSG:3979) onto that grid, so the
percentiles below are of resampled cells, not of native cells.

- Dataset: `NRCAN-Calgary_West_utm11_2020-1m`, acquired 2020-10-08. CGVD2013.
- Grid: 52 by 29 = 1508 cells, the clip window (parcel plus 5 m buffer).
- Paired cells: 1234. Missing cells: 0. Negative cells: 0. The other 274 cells of the grid are
  outside the clip mask and carry no data. The 1234 is real.
- Roof footprint (the City roof outline, area 303 m2): 307 cells, all paired. Height p25
  5.89 m, p50 7.14 m, p95 9.64 m, max 10.003 m, min 2.76 m. The max is not a clamp: the six
  highest footprint cells are 9.92 to 10.003 m, and only one reaches 9.99 m. The highest height
  anywhere in the grid is 12.09 m, outside the footprint (a tree).
- Paired cells outside the footprint: 927 (1234 minus 307). 667 of them are above 2 m. The
  earlier note "667 of 1201" divided by 1508 minus 307, which counts 274 cells with no data.
  Inside the parcel alone: 298 cells outside the footprint, 199 of them above 2 m.
- 667 is a count of cells above 2 m. It is not a count of trees or of local maxima.

## Consequences

- House massing and trees can show in P1 on lots with City ground.
- Most paired cells outside the footprint exceed 2 m (667 of 927). The 2 m threshold alone is
  far too coarse for trees, fences and shrubs. P1 must find local maxima and let the user
  confirm them.
- Heights are `inferred` unless a scan or a tape measure raises them to `user-confirmed` or
  `measured`.

## Test that would catch a wrong assumption

P1 adds a synthetic gable with exact answers: an 8 m by 10 m box with a gable ridge along the
long axis, eave 5.0 m, ridge 8.0 m, on a plane, with the DSM on a different vertical offset than
a City ground. The test expects lower roof height = eave + 0.25 x rise = 5.75 m and upper roof
height = ridge - 0.05 x rise = 7.85 m, each within 0.15 m. This pins the bias on purpose. It also
expects the pair offset to cancel. A second test builds a lot with City ground and expects heights,
not a refusal. A third expects `unknown` when `vertical_accuracy_m` is null and no product figure
exists. The datum test still refuses an input in a different vertical datum.

## Implementation note (P1a, 2026-11-30)

One deviation from the test as written above. The 0.15 m tolerance for the synthetic gable holds on a 0.25 m grid (`tests/test_structures.py`), where the sampling of the 3 m rise is fine. On the real 1 m native cells the same gable gives p25 and p95 up to 0.4 m from the continuous answer, because a cell centre samples only four heights across an 8 m width (5.375, 6.125, 6.875, 7.625). That test uses 0.4 m and says why. The edge-mixing term in sigma is a sum (`sqrt(2) x accuracy + 0.5 x cell`), where 0.5 is an assumed roof pitch; it scales with the native cell size.

On the spike lot's native 1 m cells inside the roof outline (298 cells), p25 is 5.86 m and p95 is 9.66 m, in line with the 5.89 and 9.64 above, which came from cells resampled to the lot grid. The vertical accuracy is still not recorded anywhere reachable (STAC has no figure; the project metadata geodatabase is behind a host that refuses automated clients), so a real build shows `unknown` heights until a figure is recorded with its source.

### Stating the vertical accuracy (P1a review)

`vertical_accuracy_m` is a 1 sigma in metres. A figure read from NRCan's project metadata is converted before it is recorded, and the source text must name the statistic (the CLI checks for it): RMSE is used as is (it equals sigma for unbiased errors); a figure at 95 % confidence is divided by 1.96; one at 90 % (LE90) is divided by 1.645. The record keeps the source text, so the conversion can be re-checked. A cached bundle whose recorded figure differs from the one in force is refused, so a corrected figure cannot be silently ignored.

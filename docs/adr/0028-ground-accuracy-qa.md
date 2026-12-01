# 0028. Ground accuracy QA: federal DTM against the City ground

Status: accepted for the measurement step. How the result replaces the 0.10 m guideline sigma is an owner decision, not made here.

## Context

The federal HRDEM DTM carries a guideline vertical accuracy (0.10 m, ADR 0022 follow-up). The owner's lot uses the City 20 cm DEM as ground. Both describe the same bare earth, so their difference is a measurement of how far apart two independent surveys sit on this lot. `ground_qa` reports that difference. It changes no other step's output.

## Decision

**Datum.** The City heights are CGVD28. `clip` converts them explicitly to CGVD2013 with NRCan's grids, so `work/dem.tif` is CGVD2013, like the federal DTM. `ground_qa` reads only that converted ground and never mixes datums itself. It returns `unknown` unless the records say so: `dem_sources.json` has `kind: city20` and `vertical_datum: CGVD28`, and the ground's provenance sidecar has `vdatum: CGVD2013` and a method that states the conversion (`CONVERSION_RECORD`). A ground declared CGVD2013 with no conversion, or a missing record, gives `unknown`. An HRDEM ground gives `unknown` too, because the ground is then the federal DTM. A missing or stale clip is refused, as in `surfaces`. Test: a ground whose record lacks the conversion, and a 0.20 m offset recovered within 0.005 m after the CGVD28 shift (about +0.16 m) was applied (reading the raw CGVD28 heights would give about 0.36 m, converting twice about 0.04 m). The federal rasters are checked too: a native raster that declares a vertical datum other than CGVD2013 (`declared_vertical_datum`, as `qa` does) gives `unknown`. `surfaces` stores 2D rasters, so in practice the check guards a hand-edited bundle.

**Exclusion rules (bare ground only).** Named constants in `steps/ground_qa.py`:
- `FOOTPRINT_EXCLUDE_MARGIN_M = 2.0`: ground cells within 2 m of a City footprint are dropped (a footprint is a roofline, uncertain by 2 m; the federal DTM is interpolated under and beside buildings).
- `DSM_MINUS_DTM_MAX_M = 0.30`: a federal cell whose DSM stands more than 0.30 m above its DTM is dropped (trees, cars, fences, sheds). It is above the DSM-DTM noise on bare ground and below any object worth excluding. Cells with no DSM are dropped, since they cannot be checked.
- Ground cells that are masked or `inferred` in `dem_mask.tif` are dropped (only value 1, measured, stays).
- `MIN_BARE_CELLS = 30`: fewer bare cells give `unknown` with the count in the reason and no numbers. Below that a median and a robust spread are not meaningful.

**Resampling.** The City ground is brought to the federal native grid by block mean: each 20 cm cell belongs to the federal cell that contains its centre (through PROJ in double precision when the native CRS is not EPSG:2955). A federal cell is used only with full coverage: every ground cell in it is bare and valid, there are at least `MIN_FILL = 0.9` of the nominal count, its four corners lie inside the ground raster, and the mean of the ground-cell centres lies within `CENTROID_TOL_CELLS = 0.15` (in federal cells) of the cell's centre (on a grid that is not aligned the block is lopsided, and on a slope a lopsided mean is biased by slope x centroid offset). On an aligned grid that is exactly 25 of 25 cells. The federal grid is never resampled, so its values are used as published.

**Statistic.** Offset = median of (federal DTM minus City ground). Spread = 1.4826 x MAD about that median. Both resist the few remaining contaminated cells (a low shrub, a retaining wall edge, a mis-set footprint) that a mean and a standard deviation would carry in. For Gaussian noise they equal the mean and the standard deviation. The sign is federal minus City. Both are reported to 1 mm.

**Provenance.** The result carries source, method, status `measured`, both acquisition dates, `vdatum` and `sigma_v_m`. The sigma of the offset is `null`, stated as not derived: neighbouring cells share their errors (one flight line, one geoid step), so sigma / sqrt(N) would claim a precision the data cannot give, and no independent sample count is available. `spread_m` is the cell-level scatter, not the uncertainty of the offset.

**Skipping.** The input hashes (ground files, `dem_sources.json`, `site.json`, bundle receipt and native rasters) and the constants go into `project.lock` under `ground_qa`. The path of the bundle is part of the fingerprint. Unchanged inputs skip. The output is `work/ground_qa.json`; an `unknown` result is written too.

## Limits

- A 1 m DTM against a 20 cm DEM on non-flat bare ground inflates the spread: a 1 m cell averages the slope and curvature that the 20 cm cells resolve. The block mean removes the linear part, not the rest.
- Sloped bare ground mixes slope into the difference: a horizontal misregistration of the two surfaces of d metres on a slope of s appears as a vertical difference of d x s. The offset is then a mixture of vertical bias and horizontal shift.
- The result is the accuracy of the federal ground relative to the City ground, as measured over this lot's bare cells, not an absolute accuracy. It includes the City ground's own error and the CGVD28 to CGVD2013 conversion error (`CITY20_CONVERSION_SIGMA_M`, a placeholder). It cannot be split between the two surfaces.
- It covers only bare cells, so it says nothing about accuracy under trees or buildings.
- The City ground has already been through clip's bilinear reprojection, which smooths it a little.

## Consequences

`PROJECT_VERTICAL_ACCURACY_M`, `pack.json` and every other step are unchanged. The owner decides separately whether and how this offset and spread replace the guideline sigma.

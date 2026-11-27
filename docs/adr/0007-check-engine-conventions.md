# 0007: Check engine conventions (draft)

Status: draft (2026-11-27). Fills in as the engine lands (issues 37, 39). Decisions marked **owner** need confirming.

## Data

- `rules/calgary.yaml` holds every rule value with `status` (confirmed, default, placeholder) and `source`. A placeholder threshold never produces a pass or fail: the check returns `unknown` with the would-be result in `indicative`. Today: the drainage zone and minimum slope are placeholders; the permit height (1.2 m) and combine distance (1.0 m) are SPEC defaults whose City document is still to be cited. **owner:** cite the sources; give the foundation offset (roofline to foundation).
- `checks.json` is a document, not the bare per-option list of SPEC section 6: `{version, provenance, rules, not_checked, existing_drainage, options[]}`. Every number is a `Quantity` (value, optional low/high, sigma, unit, status, prov keys, method, reason). A number cannot be written without provenance, a volume always has low/high, and an unknown is `None` with a reason.
- `options.gpkg` levels (`level_m`) are absolute CGVD2013 heights. Relative levels are refused by a sanity check against the DEM (**owner:** relative-to-benchmark levels are a possible later feature).

## Uncertainty (implemented in `slopepack.design`)

- Each cell class splits its vertical sigma into a shared **systematic** part, `sqrt(sigma_v^2 - sigma_random^2)` (all of `sigma_v` when no split is known, as for HRDEM), and a **random** cell-to-cell part. A split with random larger than the total is a provenance error and is refused.
- **Systematic band.** The whole existing surface may sit higher or lower by 2 sigma_sys (per class), which is the same as moving the level the other way. Cut and fill are computed again at the shifted surface, and the differences from the nominal values are the band. This stays correct where the level crosses the ground (a linear model gives 0 there and would let a check "fail beyond 2 sigma" wrongly). Cut and fill are **anti-correlated** through this term (a higher surface adds cut and removes fill), so a later net or balance figure must not combine the two ranges in quadrature.
- **Random part.** `sigma_r * sqrt(A * min(A, L^2))` over the area of the quantity in open cells, with the correlation length `L = max(cell, 1 m)` (placeholder; LiDAR errors are correlated, so the SPEC's independent-cell term `sigma_v * A_cell * sqrt(n)` would understate the error several times over), plus `sigma_r,inferred * A` under roofs, treated as fully correlated. Independent sources add in quadrature: `sigma_V = sqrt(sigma_sys_band^2 + sigma_rand^2 + sigma_roof^2)`.
- `low/high = value -/+ 2 sigma` (asymmetric from the systematic band), low clipped at 0. The systematic term dominates until `qa` measures it: 0.1 m over 80 m2 is about +-16 m3 at 2 sigma.
- **Bias bound.** Volumes use the cell-centre height for each cell, weighted by the share of the cell inside the terrace. On a plane that is exact for whole cells and off by up to |slope| * cell / sqrt(2) * share * cell^2 for each edge cell, about |slope| * cell^2 * perimeter / 4 in total: roughly 0.04 m3 at 0.2 m cells, 10 % slope and a 40 m perimeter, but about 1 m3 at HRDEM's 1 m cells. It is below the systematic sigma but is not in the band.
- A terrace with any part outside the DEM or on nodata has no cut or fill (`unknown`, with the missing area). Attaching an `indicative` value is a possible refinement.

## Walls (implemented in `slopepack.design`)

- **Height.** A wall is sampled every 0.25 m plus its end. At each sample the two sides are the points 0.25 m either way along the normal. A side inside a terrace of the same option (and outside keep areas) has that terrace's `level_m`; any other side is the existing ground **on the wall line** (so a sloping untouched side is not biased by the offset). Where several terraces cover a side point (a shared edge) the pairing with the larger step is used: the conservative choice. Heights are rounded to a millimetre (`round(v, 3)`) before any comparison. Terraces narrower than 0.25 m between two walls can be jumped over by the side offset; that is a known limit.
- **Sigma.** Zero when both sides are designed. With one side existing it is the largest total class sigma among the four cells the bilinear sample blends: `level_m` is absolute CGVD2013, so the comparison carries the whole systematic part, not just the random part.
- **Permit.** From the bounds of the height (`h -/+ 2 sigma`): `true` when the highest lower bound reaches the threshold; `false` only when every sample is known and the highest upper bound is below it; otherwise `null` with a reason ("no data under N samples" or "within 2 sigma of the threshold"). A wall with some unknown samples reports the highest known height and says so.
- **Combined rule.** The SPEC says walls whose `combine_within_m` buffers touch (distance up to 2 x 1.0 m); we use **distance <= `combine_within_m`** and keep the value 1.0 m. **owner:** confirm which reading the City means. Only **stacked** walls of one option combine: roughly parallel (within 30 degrees) and overlapping along their length by at least 0.25 m. An L-shaped corner drawn as two features retains the soil once and is not summed. Groups are transitive. A group's height is the sum of its members' highest heights; its bounds are the sums of the members' bounds (linear sums are safe whatever the sign of the shared systematic offset). `true` if the lower sum reaches the threshold, `false` only if every member is fully known and the upper sum is below it. A member with no data makes the group `null`.
- **Takeoff.** `block_courses = ceil(highest height / course - 1e-9)` (no buried course is assumed; **owner/contractor:** confirm), `base_gravel_m3 = length * base_width * base_depth`, `backfill_m3` = trapezoid of height along the wall times `drain_zone_m`, with ranges from the height bounds. Unknown samples give no takeoff.

## Drainage (implemented in `slopepack.design.drainage`)

- **Foundation line.** The roofline moved in by `foundation_offset_m`. The City footprints are rooflines, not foundations (ADR 0001); with no offset the answer is `unknown` (with what the roofline reading would say as `indicative`). A placeholder zone, slope or offset also gives `unknown` with an `indicative` value.
- **Transects.** Every 0.25 m along the foundation line (corners skipped), straight out along the outward normal of the counter-clockwise ring (holes ignored). The roofline band is inferred ground, so a transect **starts at the first usable point outside it** (measured or designed, outside every building), up to 3 m out, and covers `zone_m` from there. **owner:** this reads "falls away from the house" as falling away from the eaves line; the alternative (start under the eaves, always inferred) can never give a pass or fail on a real lot.
- **Fall and uncertainty.** `fall = 100 * (h_start - h_end) / zone`. Both ends existing: sigma is `sqrt(2) * sigma_random` (their random errors are independent; the shared offset cancels in a difference) over the zone. One end designed: the existing ground's total sigma. Both designed: 0. A transect passes only if `fall - 2 sigma >= minimum` and fails only if `fall + 2 sigma < minimum`; otherwise unknown. **A rise away from the house anywhere inside the zone** (a berm or raised bed, beyond 2 sigma) is a fail: water would pond against the foundation.
- **Blocked and unknown transects.** A transect that runs into any building is not counted (reported as `blocked`). Ends under a deck keep area, off the DEM or with no usable ground are `unknown`. The option is `fail` if any transect fails, else `unknown` if any is unknown, else `pass`.

## Statuses

Permit: `true` when height - 2 sigma reaches the threshold, `false` when every sample is known and height + 2 sigma is below it, else `null` (borderline or no data). Drainage and volumes: `pass | fail | unknown`; fail only when it holds beyond 2 sigma.

## Not checked (listed in checks.json `not_checked`)

Property-line setbacks, the lot-grading bylaw beyond the foundation drainage rule, fences on walls, and any other City rule not in `rules/calgary.yaml`.

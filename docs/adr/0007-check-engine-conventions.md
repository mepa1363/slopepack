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

## Statuses

Permit: `true` when height - 2 sigma reaches the threshold, `false` when every sample is known and height + 2 sigma is below it, else `null` (borderline or no data). Drainage and volumes: `pass | fail | unknown`; fail only when it holds beyond 2 sigma.

## Not checked (listed in checks.json `not_checked`)

Property-line setbacks, the lot-grading bylaw beyond the foundation drainage rule, fences on walls, and any other City rule not in `rules/calgary.yaml`.

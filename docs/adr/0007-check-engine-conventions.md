# 0007: Check engine conventions (draft)

Status: draft (2026-11-27). Fills in as the engine lands (issues 37, 39). Decisions marked **owner** need confirming.

## Data

- `rules/calgary.yaml` holds every rule value with `status` (confirmed, default, placeholder) and `source`. A placeholder threshold never produces a pass or fail: the check returns `unknown` with the would-be result in `indicative`. Today: the drainage zone and minimum slope are placeholders; the permit height (1.2 m) and combine distance (1.0 m) are SPEC defaults whose City document is still to be cited. **owner:** cite the sources; give the foundation offset (roofline to foundation).
- `checks.json` is a document, not the bare per-option list of SPEC section 6: `{version, provenance, rules, not_checked, existing_drainage, options[]}`. Every number is a `Quantity` (value, optional low/high, sigma, unit, status, prov keys, method, reason). A number cannot be written without provenance, a volume always has low/high, and an unknown is `None` with a reason.
- `options.gpkg` levels (`level_m`) are absolute CGVD2013 heights. Relative levels are refused by a sanity check against the DEM (**owner:** relative-to-benchmark levels are a possible later feature).

## Uncertainty (to be finished with the engine)

- Systematic part of the vertical error: `sigma_sys = sqrt(sigma_v^2 - sigma_random^2)`; without a split (HRDEM) it is all of `sigma_v` and there is no random term. Existing-vs-absolute-design comparisons carry the systematic part; existing-vs-existing differences do not.
- The SPEC's `sigma_V = sigma_b * A + sigma_v * A_cell * sqrt(n)` assumes independent cells. LiDAR errors are correlated, so the random term uses a correlation length `L = max(cell, 1 m)` (placeholder): `sigma_V = sigma_sys*A_q + sigma_r*L*sqrt(A_q)` per quantity (cut and fill separately), plus the inferred patch treated as fully correlated. low/high = value -/+ 2 sigma_V, low clipped at 0. The systematic term dominates until `qa` measures it (0.1 m over 80 m2 is +-16 m3 at 2 sigma).

## Statuses

Permit: `true` when height - 2 sigma reaches the threshold, `false` when every sample is known and height + 2 sigma is below it, else `null` (borderline or no data). Drainage and volumes: `pass | fail | unknown`; fail only when it holds beyond 2 sigma.

## Not checked (listed in checks.json `not_checked`)

Property-line setbacks, the lot-grading bylaw beyond the foundation drainage rule, fences on walls, and any other City rule not in `rules/calgary.yaml`.

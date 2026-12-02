# Yard Designer M3 (Shape: grading stamps) verification

Branch stack (each PR is based on the previous one; the owner merges in this order, after M2-00
if that is merged first): M3-01 → M3-02 → M3-03 → M3-04 → M3-05 → M3-07 → M3-08 → M3-09 →
M3-06 (node half) → this report. Nothing here is merged.

## Built (pure logic on rasters, exact answers, Python = authority, TS = preview)

| Task | Where | Exact answer, both languages |
|---|---|---|
| M3-01 | `viewer/src/yard/kernel/{raster,protocol,handler,client}.ts`, `worker/kernel.worker.ts` | 512² Float32Array round trip: identical bytes, original buffer detached; wrong protocol version and malformed requests get coded replies |
| M3-02 | `src/slopepack/grading.py`, `kernel/stamps.ts` | z = 0.2·y, 0.2 m grid, 4×6 m pad at level 2.0: 600 inside cells exactly 2.000, outside unchanged |
| M3-03 | same | flat z = 0, 4×4 pad at 1.0, 3:1: 1.5 m out = 0.5 ± 1e-9, footprint ends between 2.9 and 3.1 m; cut batter mirrored; wall edges get none |
| M3-04 | `design.volume_result` (extracted from `cut_fill`, unchanged behaviour), `grading.cut_fill_design`, `kernel/cutfill.ts` | cut = fill = 3.600 m³ (to 1e-9), equal to `design.cut_fill` on the polygon including the 2σ ranges; concept cells excluded (reason `concept`); preview is `unknown` on no data or a batter that never reaches the ground |
| M3-05 | `grading.terrace_walls`, `wall_report`, `kernel/walls.ts` | 1.00 m → pass against 1.2 (`default` shown); 1.40 m → fail "needs a permit / professional review"; placeholder rule → `unknown` with an `indicative` value; every one of 33 samples equal in both languages (5 mm tolerance) |
| M3-07 | `grading.step_layout`, `steps_report`, `kernel/steps.ts`, rule `steps.max_riser_m` (placeholder) | Δh 1.02, max 0.17: 6 risers of 0.170, 5 treads, run 1.50 m; riser chip `unknown` |
| M3-08 | `PathSpec`, `path_slopes`, `kernel/path.ts` | on z = 0.2·y: along x cross 20.0 %, long 0.0 %; along y long 20.0 %, cross 0.0 %; regrade flattens cross to < 1e-9 (axis-aligned) |
| M3-09 | `BermSpec`, `cosine_profile`, `kernel/stamps.ts` | berm h 0.5 w 2.0: centreline 0.500, edge 0.000; swale mirrors it; berm = fill, swale = cut, equal volumes |
| M3-06 (node half) | `kernel/solids.ts`, `worker/solids.worker.ts`, dependency `manifold-3d@3.5.5` | 5 × 0.2 × 1.0 m wall: volume 1.000 ± 1e-6, manifold; stair body volume exact; WASM not loaded until the first solid is asked for |

Shared fixtures: `tests/fixtures/yard/grading/*.json` and `tests/fixtures/yard/tolerances.json`
(spec §6.4: cut/fill max(0.05 m³, 1 %), slope 0.1 pp, wall 5 mm, pure-logic parity 1e-9). The
probes, counts and plan numbers in the fixtures are hand-written analytic answers. The
`design_sum` / `changed_cells` / `engine_*` values are regression checksums written by
`tests/yard/regen_grading_fixtures.py`; they lock Python and TS together, they are not independent.

## Blocked (needs M2; nothing stubbed)

At the time of writing only `M2-00` (#191, test-page prep) is open; there is no M2 scene, camera,
HUD or material registry.

- **M3-06 page half**: preview geometry shown until the solid arrives; the "WASM loaded only after
  the first wall commit" network-log test; the `viewer/bundle-budget.json` key for the manifold
  WASM and the ADR 0029 line (needs a lazy chunk to measure; the raw sizes are below).
- **M3-10** overlays (slope heat-map, cut/fill map, contours ≥ 2σ, flow arrows): needs the terrain
  height texture and TSL materials (M2-01, M2-02) and the storybook renderer (M2-11). The slope
  and contour maths can be written first if the owner wants it.
- **M3-11** Shape interaction (draw a pad, level handle snapping 0.05 m, edge types, concept
  brush, one coalesced undo step, latency budgets): needs cameras and Plan mode (M2-04), BVH
  raycast (M2-01), labels (M2-07), the HUD (M2-10) and `copy.ts` (M2-12).

## Measured

- Python grading tests: `tests/yard` (≈ 92 tests, ≈ 3 s). TS: `npm test` ≈ 190 tests.
- 512 × 512 grid, one 50 × 50 m pad with batter on all four edges: Python 18 ms, TS (node, Float32
  input) 46 ms for one rasterisation. The M3-11 ghost-latency budget is p95 ≤ 100 ms; the TS loop
  scans the whole grid per stamp, so clipping to the pad's bounding box grown by the batter reach is
  the first optimisation if the phone measurement needs it.
- manifold-3d 3.5.5: `manifold.wasm` 543 kB raw / 206 kB gzip, `manifold.js` 82 kB raw / 19 kB gzip.
  Both load lazily; neither is in any entry or existing chunk (the bundle-budget test passes).

## Decisions I took (please confirm or overrule; each is recorded here, not yet in the spec)

1. **Per-edge type** is one string param `edges`, one letter per ring edge (`w` wall, `b` batter),
   not the spec's per-edge `edge: "batter" | "wall"` objects. Default for a terrace is all walls.
2. **Swale** is a `berm` stamp with a negative `height_m`.
3. **A `wall` stamp changes no cells**; wall edges of a terrace are derived (`<id>:e<i>`), never stored.
4. **A batter writes only cells no pad owns**, computes against the existing ground, and reports
   `daylit = false` when it reaches the grid border; cut/fill is then `unknown` (never an
   understated number).
5. **Berms add on top** of terraces and paths of their role regardless of document order; concept
   goes last and relabels cells `concept`.
6. **`path` target slopes are the stamp's own parameters** (cross default 2 %), not City rules, so
   there is no `path.*` rule. `regrade` flattens the ribbon (cross slope 0) from the design so far;
   it does not cut or fill to a long-slope limit, it only reports the stretches over it.
7. **Steps do not regrade**; the riser is read from the design raster at the two ends of the line.
   The ends are taken as designed levels, so no σ is added to the rise (an end on untouched ground
   carries the DEM σ). `steps_report` returns `unknown` for a concept stamp or an end with no data.
8. **`steps.max_riser_m` is a placeholder rule (0.17)**, added to `calgary.yaml` and the golden pack
   numbers; it appears in every pack's rule list.

## Open decisions and gaps

- **The engine does not run these stamps yet.** `studio/design.py::write_options` still refuses
  drafts with stamps other than the M1 terrace, and Draft v3 accepts only `kind: "terrace"` with
  `level_m` (`design_ops.py`, `doc/apply.ts` refuse the rest as `not_supported`). Until a follow-up
  adds the stamp kinds and params to the document (Python + TS parity, `refusals.json`) and wires
  `grading.py` into `options`/`checks.json`, the §6.4 "preview vs engine" gate is exercised only
  through these shared fixtures. That follow-up touches `design_ops.py`, `apply.ts` and
  `studio/design.py`, which M4-04 and M5-02 also edit, so I did not start it in parallel.
- **WASM budget** (owner's call): a new `viewer/bundle-budget.json` key, ADR 0029 decision 3 and
  `test_budget_file_follows_adr_0029` change together once the lazy chunk exists.
- `wall` stamp with `top_m` / `face` is not built; `wall_report` takes any line.
- `wall_report` reads the non-terrace side from the existing ground (as `design.wall_heights`
  does), so a batter, berm or path on that side is not seen by the check.
- A regraded ribbon narrower than about two cells reports a conservatively high cross slope.
- `StepsSpec` defaults (width 1.0, landing every 0) differ from spec §5.1 (1.2, 12), and the layout
  does not check that the run fits the drawn line.
- `package-lock.json` gained entries for already-declared dev dependencies (gltf-transform, sharp)
  when `manifold-3d` was installed; the lock was behind `package.json`.
- If M2-00 merges first, its `npm test` glob replaces the explicit test list this stack extends
  (take its version on conflict).
- The whitebox binary was copied from the main checkout's venv into this worktree's venv to run the
  pack tests; nothing was downloaded.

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


## M3 finish (second session): what changed, the gate, what is still open

Three PRs, each from `main`, none merged:

| Task | PR | Exact answer |
|---|---|---|
| M3-10 overlays | #259 | z = 0.2·y: every interior cell 20.0 % → class 10–20 %; σ 0.15 m → contour interval 0.50 m (≥ 0.30 m); 147 contour segments at y = 2.5 / 5.0 / 7.5; arrows (0, −1); cut/fill white within ±σ; overlay pixels equal the palette (±3, software GL) and sit on the right cell (no half-cell shift) |
| M3-06 page half | #263 | 5 × 0.2 × 1.0 m wall: volume 1.000 ± 1e-6, `isManifold`, mesh signed volume 1.000 ± 1e-6; no manifold or worker request before the first wall commit, exactly one wasm request after; WASM budget 230,000 B gzip (measured 208,680 B) in `bundle-budget.json` and ADR 0029 |
| M3-11 pure logic | this branch | rectangle (CCW), clicked corners, snap 0.05 m in whole mm, 30 moves + release = one undo step, edge toggle, 250 ms ease, brush-only (concept) draft: cut = fill = 0 with reason `concept: N cells are concept ground and excluded from checks` (same text as Python) |

### Latency (laptop, node CPU only; not the spec gate)

One pad with batter, 512 × 512 grid, 0.5 m cells, 60 runs: median 15 ms, p95 35–43 ms for rasterise + prism
sum (`tests/yard/ghost-latency.test.ts`). It was p95 ≈ 430 ms before the rasteriser skipped tiles the batter
cone cannot change (`padTiles`; identical output to the full pass, tested on a ditch, a bank at the border and
25 seeded random grounds). This is CPU work only: no frames, no worker round trip, no GPU.
**Ghost p95 ≤ 100 ms on a laptop with frames: `unknown` (not measured). Phone stamp-to-chip ≤ 150 ms: `unknown`.**

### The M3 gate is NOT met, and cannot be from this code

"The owner builds a terrace with a wall and steps on their own slope, the numbers match the engine, walls over
the screen limit are flagged." Three things block it. None is a defect in the three PRs; they are gaps between the
plan and the repository, so I stopped here (per the working rules) instead of inventing a route.

1. **Studio does not use the Yard Designer stack.** `viewer/src/studio/*` still uses `scene.ts` terrain and the
   server draft undo. Nothing imports `History`, `Sync`, `kernel.worker.ts`, `solids.worker.ts`, `GpuTerrain`,
   the Solid HUD or the M2 cameras. So there is no Shape tool, no overlay toggle and no wall commit to hook in
   the app. What exists: pure logic (`interact/shape.ts`, `kernel/*`), `GpuTerrain.setOverlay`, `WallSolids`, and
   test pages (`yardtest`) that prove each behaviour. Wiring them is the integration task (D1, issue #78 is the
   nearest); it also needs `worker.format = "es"` in `vite.studio.config.ts` and one anchoring convention for the
   wall preview and solid.
2. **The document and the engine refuse most stamps.** Draft v3 (`doc/apply.ts`, `design_ops.py`) accepts only a
   `terrace` stamp with the single param `level_m`; `studio/design.py::Stamp` is `Literal["terrace"]`;
   `write_options` refuses drafts with stamps; nothing feeds `grading.py` into `options` / `checks.json`. So edge
   types, the concept brush, walls, steps, paths and berms cannot be saved, and the "numbers match the engine"
   check has nothing to compare. This is the follow-up the first M3 session described; it edits `design_ops.py`,
   `apply.ts` and `studio/design.py`, which M4-04 and M5-02 also touch. Proposed split: **M3-11a** (doc + engine
   stamp params: `edges`, `batter_ratio`, concept brush as a stamp kind; Python + TS parity, `refusals.json`,
   `specs_from_draft`, wiring into `checks.json`) and **M3-11b** (Studio Shape interaction on top).
3. **Wall solids need heights from the engine.** The solid is built from a size; the wall height must come from
   the engine's `design.wall_heights` with its range. `SolidInfo.volume` has no provenance or low–high range yet.

### Decisions for the owner

- Steepness classes: spec §5.4 has 6, UI §2.2 has 4. Built the spec's 6.
- Level step: plan says 0.05 m; UI §5.8 says 0.10 m (0.05 with Shift). Built 0.05 m (`LEVEL_STEP_M`).
- Flow-arrow noise threshold uses one DEM σ and the design-raster cell size; designed cells are exact, so a
  per-cell σ would show gentle fall on pads (spec §5.3).
- Overlays are opaque (alpha 255) so pixels equal the palette; inferred cells are washed toward grey.
- Wall solids are positioned at the wall's corner (assumption, not yet placed on a line).
- The windowed rasteriser is TS-only; Python (the authority) still visits every cell.
- Concept brush as its own stamp kind (`concept_brush`, a LineString) is proposed for M3-11a, not built.

## M3-11a: stamps in the document and the engine (issue #297)

Two PRs: the document half (PR #327) and the engine half (this branch). Owner decisions of 2026-12-03 are
recorded in ADR 0029 (M3-11a notes) and ADR 0028.

| Check | Exact answer | Where |
|---|---|---|
| Add a terrace with no `edges` or `batter_ratio` | stored `edges` = `wwww`, `batter_ratio` = 3.0, both source `default`; `level_m` untouched | `tests/yard/test_parity.py`, `viewer/tests/yard/parity.test.ts` |
| Outline of 80 edges / 81 edges | accepted / refused ("Simplify the outline"); `edges` of 81 letters refused | `refusals.json`, `stamps.json` |
| A patio drawn before the change with 81+ edges | still readable; a level change works; an outline or `edges` edit is refused | parity tests (both languages), `test_draft_v3.py` |
| 10 × 8 m pad at 1000.7 m on z = 1000 + 0.1·(x − 705000), all walls | cut = fill = 10.0 m³ (rel 1e-6) with a low–high range; changed area 80 m²; four walls `<id>:e0..e3`, each 0.500 m | `tests/test_check_stamps.py` |
| Same pad at 1002.0 m | fill 104.0 m³ (rel 1e-6), cut 0; wall heights 0.8, 1.8, 1.8, 1.8 m; three walls flagged `permit` | same |
| Edges `wbww` | three walls; cut and fill equal the grading kernel run directly (1e-9); batter reaches the ground (`daylit`) | same |
| Concept brush alone (raise, r 1.0 m, 0.3 m) | cut = fill = 0 with range 0–0; reason `concept: 16 cells are concept ground and excluded from checks`; `concept_area_m2` 16.0 | same |
| A brush over a pad | volumes, changed area and walls are those of the pad without the brush (10.0 m³, 80 m²); `concept_area_m2` 16.0 and the reason say what the brush reshaped | same |
| Drawn terrace (or wall) and a brush or pad in one option | refused; stamps in A with drawn terraces in B are fine | same |
| A keep area under a wall edge | wall heights unchanged (0.5 m); the overlap is a `protected` finding (the stamp regrades it) | same |
| A pad past the DEM | cut, fill and changed area are `unknown` with a reason, never a partial total | same |
| Clockwise pad `wbww` | derived walls `e0`, `e2`, `e3` have the exact input edge lines | same |
| Drawn terrace and a stamp in one option | refused, naming both and how to fix it; keep areas mix freely | same |
| Stamp pad over the parcel edge | `outside_parcel` fail; a relative level (0.0 m) is refused as not an absolute CGVD2013 height | same |
| Drainage of a stamp option | `unknown`, reason says stamps are not in the model | same |

**Soil-volume method.** Cut and fill come from the rasterised design (cells by centre), so an edge can be one cell off
(0.2 m on the browser grid; 1 m on this test lot). Walls are the engine's `wall_heights` along each `w` edge. `checks.json`
stays version 1 (new fields are optional); the check step is version 9, so every lot's checks go stale once.

**Honest limits.** A stamp's pad has surface `unset` (counted as usable ground, labelled); its walls are costed as block because no wall type is chosen; a batter that touches a missing-ground cell inside the grid is caught by the `unsupported` finding, not by `daylit`; the rasteriser runs once per check and again inside the spatial checks (a windowed version is a later optimisation); Studio does not highlight a mixing refusal (the message names loader ids, no fid); the DXF and pack show pads without their batter extent.

**Not in this PR:** plants and paint are still refused by `write_options` (a small follow-up lets them through with a
`not_checked` line); steps, path, berm and wall stamp kinds; the TypeScript `specsFromDoc` and its parity fixture
(they come with M3-11b, which is the first consumer); hardware latency (still `unknown`).

## M3-11b: the Shape surface in the Yard app (issue #335)

`?ui=yard`, verb 1 (Shape). A level terrace (drag a rectangle or click corners, Enter or the first corner closes
it), a level handle (two step buttons, a drag strip at 1 cm a pixel, ArrowUp and ArrowDown), one wall or gentle
slope toggle per edge, a rough sketch (concept brush, raise or lower), four overlays, and chips that show the
kernel's preview until the engine's `checks.json` is current for the saved design, then the engine's number.
Built on the doc and engine halves (#327, #333); nothing in them changed.

| Check | Exact answer | Where |
|---|---|---|
| Specs of a stored design | stamps first, then brushes, shifted by the origin; `edges` and `batter_ratio` used as stored, never defaulted; the Python and TypeScript results equal one fixture | `tests/yard/test_specs_from_doc.py`, `viewer/tests/yard/specs.test.ts` |
| Level snaps and steps | flat 1000.0 m gives 1000.0; mean 1000.73 gives 1000.75; a step is 0.05 m; a drag is one `update` op | `shape-ops.test.ts`, journey |
| Outline refused | fewer than 3 corners, no area, self-crossing, 81 edges ("Simplify the outline"); 80 accepted | `shape-ops.test.ts` |
| Pad drawing | drag (0,0)→(4,6) = the counter-clockwise rectangle; clicks close on the first corner; Enter after two corners gives nothing | `pad-draw.test.ts` |
| Brush stroke | 1000 collinear points become 2; an L keeps its corner; a 2000-point zigzag is cut to at most 500 with both ends kept | `shape-ops.test.ts` |
| Preview volumes | the M3-04 setup gives cut = fill = 3.600 m³; a brush on the pad changes neither and adds `concept: N cells are concept ground and excluded from checks`; a pad past the grid gives `unknown` with the engine's reason | `shape-preview.test.ts` |
| Chips | engine value current: `10.0 m³ (9.6–10.4)` badge D; preview: `~10.0 m³` badge ~; an engine `unknown` is never replaced by a preview number; `s2:e0` never matches pad `s`; a preview never states a permit | `shape-chips.test.ts` |
| Engine client | request bodies and order, a failed job's message passed through unchanged | `engine-checks.test.ts` |
| Journey: lot at 1000.0 m, 6 × 6 m pad north of the house | new pad 1000.0 m, edges `wwww` and ratio 3.0 both `default`; steps and one drag give 1000.10 then 1000.50; one undo returns 1000.10 and redo 1000.50; **preview fill 18.0 m³ = 0.5 × 36 cells × 1 m², and the engine says 18.0 m³** with 4 walls of 0.50 m; with the south edge a gentle slope the browser preview and the engine give the same number | `tests/studio/test_yard_shape.py` |
| Journey: wall height and the permit rule | at 1.50 m the engine says "permit rule not known: the height is within 2 sigma of the 1.2 m threshold" (the lot's σ is 0.5 m) and the panel shows it; at 2.50 m all 4 walls say "needs a permit / professional review" | same |
| Journey: rough sketch | stored as a brush with default radius and strength; the panel says "concept: excluded from checks"; the engine's dig and fill are the same before and after the stroke | same |
| Journey: overlays | steepness and dig/fill are exclusive and clear; contours appear (interval 1.0 m, the least that is at least 2σ); flow arrows stay at 0 because a 1:3 slope does not beat a 0.5 m σ (no false precision) | same |
| Wall solids | the lazy worker and the manifold WASM run under `vite.studio.config.ts` (`worker.format = "es"`); the solid replaces the preview box (`data-wall-solids` counts them); the WASM stays within its 230,000 B gzip budget | journey, `test_bundle_budget.py` |

### Gate evidence

The M3 gate is "the owner builds a terrace with a wall on their own slope, the numbers match the engine, walls over
the screen limit are flagged". On the synthetic lot this now runs in a browser: draw, set the level, set edges,
check with the engine, and the preview equals the engine's number; a wall over the rule by more than 2σ is flagged
and one within 2σ is shown as unknown, not as a pass. It has not been run on a real lot.

### Where this differs from the spec (recorded, ADR 0029 M3-11b notes)

- **The preview runs on the main thread**, not in the kernel worker (spec §4.2 and §6.4). The worker has no grade
  op. The preview is one function (`gradePreview`) so it can move into the worker later; the engine's numbers
  decide, whatever the preview says.
- **The level handle and the chips are in the panel**, not anchored in the 3D view next to the pad. The label
  layer is not wired into the app viewport.
- The level step is 0.05 m (UI §5.8 says 0.10 m, 0.05 with Shift): unchanged from M3-11.
- Wall thickness in the scene is 0.2 m, a drawing size (`WALL_THICKNESS_M`), not a design number.
- A wall solid is only built after a committed change, never while a handle is dragged.

### Still `unknown`

- Ghost p95 ≤ 100 ms on laptop hardware with frames, and phone stamp-to-chip ≤ 150 ms. The surface writes
  `performance` measures named `shape-ghost`, but no number was recorded on real hardware.
- Behaviour on a real lot with a real slope and a real wall.
- Overlays on a lot that also has paint: the paint blend replaces the terrain's colour node and may hide the
  overlay. Not checked.
- A pad above the lot's highest point: after `setHeights` the terrain's normals and bounding box are not
  refreshed, so shading and culling of a raised pad are approximate. Not checked by eye.

### Not in this PR

Edge picking in the 3D view, corner editing, retaining wall / steps / path / mound tools (the engine can check
them; the app does not draw them), the kernel `grade` op, and the one-click "turn this drawn terrace into a stamp"
and "plants and paint are not checked yet" follow-ups the owner asked for. "Check with the engine" fails with the
engine's own message on a design that has plants or paint (`write_options` refuses them); the next PR lifts that.

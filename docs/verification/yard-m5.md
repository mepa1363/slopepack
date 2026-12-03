# Yard Designer M5 verification (Paint and Draw)

Written by the M5 finish session. M5 is in eight PRs (the gate PR is the eighth); the owner merges. Hardware budgets are
`unknown` unless the row says it was measured on real hardware.

## PRs

| Task | PR | What | State |
| --- | --- | --- | --- |
| M5-03 data | #189 | `paint` op in Python and TS, 0.10 m lattice | merged |
| M5-01 helpers | #190 | freehand helpers moved to `yard/interact/freehand.ts` | merged |
| M5-02 logic | #192 | drawn patio = one `batch`, lawn = fill | merged |
| M5-05 wind + idle | #253 | loop ambient mode (stops 10 s after input), `wind.ts`, `wind-node.ts` | merged |
| M5-03 render | #260 | `paint-texture.ts`, `splat.ts` (TSL blend, triplanar over 20 %), terrain `slope` attribute | merged |
| M5-04 grass | #267 | `grass-place.ts`, `grass.ts`, `grassRadiusM`; stacked on #253 and #260 | merged |
| M5-01 ink + report | #273 | `createInk`, Studio uses it, Solid `CorrectionReport` over a pure model, real engine fixtures | open |
| M5-06 gate | (this branch) | bake-off `?grass=yard`, `measure_perf.py --grass yard`, this report | open |

#273 and the gate PR are independent of each other.

## Exact-answer tests (all written first, seen failing, then passing)

| Plan row | Test (`tests/yard/*` is `viewer/tests/yard/*`) | Answer |
|---|---|---|
| M5-05 | `tests/yard/loop.test.ts` (fake clock) | ambient on, 16 ms ticks: 625 frames, the last at t = 10,000; nothing pending at 10,100 ms. `input()` wakes it; the wind clock counts only awake frames |
| M5-05 | `tests/yard/wind.test.ts` | exact values of the two-sine field; strength 0 = `[0, 0]` |
| M5-03 | `tests/yard/paint-texture.test.ts` | 1.0 m disk: 20 x 20 window, 316 painted texels; asymmetric two-row window; 20 % is not triplanar, 20.01 % is |
| M5-03 | `tests/viewer/test_yard_splat.py` (headless WebGL 2) | lawn disk = 316 x 100 px, exact pixel boxes for two classes; triplanar switches at the 20 % fold within 2 px |
| M5-04 | `tests/yard/grass-place.test.ts` | disk cells 20,108 (r 8) and 70,688 (r 15); half lawn: medium 25,000, low 5,000, high 150,000; all lawn = cap; none = 0; every blade in a lawn cell with jitter in [0.05, 0.95) |
| M5-04 | `tests/viewer/test_yard_grass.py` | the ID pass: paint classes drawn flat, blades flat green; no green pixel farther than the blade reach from a lawn cell. A control run with blades everywhere failed it once by hand (not in the suite) |
| M5-01 | `tests/yard/freehand.test.ts`, `correction-report.test.ts`, `tests/viewer/test_yard_report.py` | `createInk` sampling, misses, second finger; report text equals the engine's real words |

The ADR 0024 geometry tests (noisy 4 x 6 rectangle, 10 degree rotation not squared, 0.6 m gap stays open) are Python in
`tests/test_drawing.py` and were not changed; the cleaner stays in the engine.

## Gate

| Budget | Result |
|---|---|
| Phone orbit budget with grass on at `medium` | **unknown.** No phone was run. Nothing here is a phone number. |
| Laptop orbit with the real grass at `medium` (50,000 blades, all-lawn 15 m disk) | **indicative, not a runbook budget run**: Apple M1, headed Chromium on the real GPU, 1200 x 800: webgpu 60.00 fps (p95 17.8 ms), webgl2 60.00 fps (p95 18.6 ms); the harness gave `pass` for `orbit_fps`. One run each (the runbook asks for three, worst reported), at pixel ratio 1 on a display whose native ratio is 2, with the machine loaded by other sessions (load average about 12), and both backends sit at the 60 Hz cap, so it shows no headroom. Details in `yard-bakeoff.md`. |
| Initial bundle (first 3D frame set) | unchanged: splat, grass and wind load only from lazy code and no product entry (index, studio) imports them yet; only the bake-off and test pages do. `tests/viewer/test_bundle_budget.py` passes on each branch |

## Not built, and why

- **Studio wiring (pointer UI on the Yard scene, splat and grass mounted, wind clock fed from `loop.ambientMs`).** Studio's 3D view is
  the legacy WebGL renderer; the TSL splat and grass need the yard `WebGPURenderer` adapter. The Studio-on-yard-renderer switch (D9 in ADR 0029,
  M2-09b) is not done, and Studio has no paint tool. The M5-01 ink change is therefore only the state machine swap in the existing Studio view
  (reviewed line by line, no browser test of the 3D stroke; only the pure state machine is unit-tested). The new report component is mounted
  only on the test page.
- **Loop input events.** Pointer, wheel and key events are not yet wired to `loop.input()`. `setAmbient(false)` on blur, hidden tab or reduced motion is not wired either.
- **Wind on shrubs and trees.** No vegetation renderer exists (M4 plants are not drawn); massing trees share one cached material. `windOffset` is ready for them.
- **Re-placing blades as the camera target moves** (and `groundAt` from the drawn terrain, not the DEM).
- **Phone and WebGPU runs of the pixel tests.** Pixel tests ran on headless WebGL 2 with software GL; no timing taken there.

## Open decisions for the owner

1. **Laptop lawn density.** The radius depends on phone vs laptop and the cap on the tier, so a laptop on `medium` gets 50k blades over a 15 m disk (about 70 per m2, 0.7 per cell) against about 250 per m2 on a phone. Options: scale the radius with the tier, or set a density target. Not changed (ADR 0029 M5-04 notes).
2. **Blade placement stability.** The fractional share of blades goes to cells by scan order, so extra blades shift when the target moves a cell. A per-cell hash trades about 1 % of exactness for stable placement.
3. **Look of the report.** The UI guide has no Paint and Draw section; the report follows tokens (§2) and copy (§7). Confirm.
4. **Paint over inferred ground.** In the final view paint covers the grey wash that marks inferred cells. Decide for the wiring PR (keep the cue, or record the choice).
5. **Phone paint size.** A painted area over 1,024 cells a side on a phone is refused (`PaintRefused`), not cropped. Confirm.
6. **Blade shape.** One leaning triangle, not an arch; add a middle vertex pair if the look needs it.
7. **Earlier open decisions** from the first M5 session (#189, #190, #192) still stand: one paint raster per draft, no eraser class, stroke points range-checked to 0..1e7 only, chat-origin paint refused, mean-ground rounding, a patio is a stamp plus pavers paint, the plan's "disk at the origin" is a lattice point outside the EPSG:2955 extents.

## Full strict suite

`CI=1 uv run pytest` on this branch before the review fixes: 1546 passed, 6 skipped, **3 failed**, all Playwright journeys in `tests/studio/`
(`test_adopt_journey.py` twice, `test_eave_journey.py` once), in files this work does not touch. Re-run alone, all of `test_adopt_journey.py` and
`test_eave_journey.py` pass (4 passed): they failed under a machine load average of about 50 from the parallel sessions, so I read them as load flakes,
not as regressions. `npm test`, `tsc`, `ruff check` and `ruff format --check` were green.

## Setup notes

`work/bakeoff/` holds the measurement JSON (gitignored). The WhiteboxTools binary was copied from the main checkout (not downloaded).

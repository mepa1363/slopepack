# Yard app: Paint surface (SURF-paint, issue #314)

Wires M5 (Paint and Draw) into the Yard app as `viewer/src/yard/app/surfaces/paint/`. Hardware budgets are `unknown`
unless the row says it was measured on real hardware.

## What it does

- **Ink tool** (`paint-ink`): a freehand stroke on the ground, sent to the engine's `POST /drawings/preview` (ADR 0024). The engine
  cleans the stroke and writes every sentence of the report; `CorrectionReport` shows it as written, with the choice between the
  cleaned shape and the raw stroke. The owner then picks what it becomes. A closed stroke can be a **patio** (one `batch`: a terrace
  stamp at the mean ground, a preview with `src: "default"`, plus pavers paint) or a **lawn** (a fill). Bed, path and fence are listed but
  disabled: `drawnShapeOp` does not build them yet (path waits for the M3 path stamp; beds and fences use Studio's drawn-object route).
- **Brush tool** (`paint-brush`): the six paint classes, radius 0.25 / 0.5 / 1 / 2 m (`[` and `]` step it), one `paint` op per stroke.
- **Scene layer**: TSL splat blend with triplanar sampling over 20 % slope, near-field grass on lawn cells only (blade cap by tier,
  radius 8 m phone / 15 m laptop), redrawn only when `doc.paint` changes or the ground arrives. Loaded as a lazy chunk.
- All edits go through `ctx.store.dispatch`. Paint and drawn shapes never change measured ground.

## Tests (written first, seen failing, then passing)

| Test | Answer |
|---|---|
| `viewer/tests/yard/paint-surface.test.ts` (10 tests, passing) | closed stroke offers exactly patio and lawn, open one nothing; report says "This can be a patio or lawn."; a patio is one batch (2 ops), 2,400 pavers cells for a 4 x 6 m ring, one history entry, one undo returns the document byte for byte, redo restores it; 1.0 m lawn disk = 316 cells, 0.5 m = 80 cells in 10 runs; preview retries once with the engine's revision after a 409; engine words carried on a refusal |
| `tests/studio/test_yard_paint.py::test_the_paint_panel_offers_the_pen_and_the_brush` (passing, forced `?renderer=webgl`) | the panel, both tools, the six classes and radii |
| `tests/studio/test_yard_paint.py::test_draw_a_patio_undo_redo_paint_a_lawn_and_find_it_after_a_reload` | **written, not run.** It needs `ctx.ground` (below) |

Run so far: `npm test` 572 passed; `tsc` clean; `ruff format --check` and `ruff check` clean; `test_hud_copy`, `test_yard_app_layering`,
`test_node_test_coverage`, `test_bundle_budget`, `test_rule_wording`, `test_frozen_boundary`, `test_yard_app` passed. The strict full suite
was **not run** on this branch.

## Not done, and why

- **`ctx.ground` is not on `main`.** The surface reads the ground only through `ground.ts` (`groundOf(ctx)`: terrain, GPU terrain, camera, pack origin,
  `pick(e)` in EPSG:2955). Until the app core publishes it, `session.ground` is null: the tools refuse to start and the panel says the ground is
  loading. So the Playwright journey (draw, patio, report, undo, redo, lawn disk, reload) and any 3D pixel check could not run. Strict mode turns a skip
  into a failure, so the journey is not marked skipped; the PR waits for the ground PR. Shape assumed: `{ terrain, gpuTerrain, camera, target?, origin: {e, n, h}, pick(e) }`.
  If the real shape differs, only `ground.ts` changes.
- **Wind clock.** `SceneHost` gives no access to `loop.ambientMs`, so grass has the shared wind field's shape but no animation yet.
- **Grass follows edits, not the camera.** Blades are placed when paint changes, around the camera target (when `ground.target` exists, else the camera).
- **Tool lifecycle tests** (down, cancel, second pointer, the stale review answer) have no node test yet. The stale answer is guarded by a session-level counter.

## Gate (M5)

| Budget | Result |
|---|---|
| Phone orbit budget with grass on at `medium` | **unknown.** No phone was run. |
| Laptop orbit with grass | **not run** on this surface (no ground, so no grass drawn). The M5 render-only measurement (Apple M1, 60 fps, one run each backend, no headroom) is in `yard-m5.md`; it is not a number for this surface. |
| Bundle | `npm run build` passes. The mount chunk is 31,940 B gzip level 9 (budget 200,000 B); the splat, grass and render code are a lazy `import()`. `test_bundle_budget.py` passes. |

## Open decisions

1. Offering bed, path and fence needs the M3 path stamp and the drawn-object route; until then they are disabled with a sentence.
2. The patio level is a preview default (mean ground under the shape); the engine's grading check replaces it.
3. Grass re-placement as the camera moves, and the wind clock, need hooks from the app core.

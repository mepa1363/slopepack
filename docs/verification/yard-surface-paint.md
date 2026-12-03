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
| `tests/studio/test_yard_paint.py::test_draw_a_patio_undo_redo_paint_a_lawn_and_find_it_after_a_reload` (passing twice in a row, forced `?renderer=webgl`) | draw a closed stroke on the real ground, see the engine's report ("This can be a patio or lawn."), choose Patio (On the ground: Pavers), `z` removes it, `Shift+Z` restores it, paint a 2 m lawn disk with the brush, wait for the autosave, reload, find "Lawn, Pavers" |

Run so far: `npm test` 582 passed; `tsc` clean; `ruff format --check` and `ruff check` clean; `test_hud_copy`, `test_yard_app_layering`,
`test_node_test_coverage`, `test_bundle_budget`, `test_rule_wording`, `test_frozen_boundary`, `test_yard_app` passed. The Paint and app Playwright journeys pass. The strict full suite result is in the PR.

## Not done, and why

- **A project with no option cannot take a drawn shape.** The engine's `/drawings/preview` (and a patio or lawn op) needs an option slot, and a fresh
  project's draft has none; the app cannot add one yet (`canAdd={false}`). The journey adds option A through the design API with the same `set_option`
  op the app would send. The app needs an "add option" step before Paint can be the first thing an owner does.
- **First preview costs a 409.** The surface does not know the Studio project revision (it is not in `AppContext`), so it asks with 0, reads `current`
  from the engine's stale answer and asks again. Exposing the revision would save a round trip.
- **Wind clock.** `SceneHost` gives no access to `loop.ambientMs`, so grass has the shared wind field's shape but no animation yet.
- **Grass follows edits, not the camera.** Blades are placed when paint changes, around the camera position (the app core publishes no orbit target).
- **Tool lifecycle tests** (down, cancel, second pointer, the stale review answer) have no node test yet. The stale answer is guarded by a session-level counter.

## Gate (M5)

| Budget | Result |
|---|---|
| Phone orbit budget with grass on at `medium` | **unknown.** No phone was run. |
| Laptop orbit with grass | **not run** on this surface (the ground exists now, but no run was done on it). The M5 render-only measurement (Apple M1, 60 fps, one run each backend, no headroom) is in `yard-m5.md`; it is not a number for this surface. |
| Bundle | `npm run build` passes. The mount chunk is 31,940 B gzip level 9 (budget 200,000 B); the splat, grass and render code are a lazy `import()`. `test_bundle_budget.py` passes. |

## Open decisions

1. Offering bed, path and fence needs the M3 path stamp and the drawn-object route; until then they are disabled with a sentence.
2. The patio level is a preview default (mean ground under the shape); the engine's grading check replaces it.
3. Grass re-placement as the camera moves, and the wind clock, need hooks from the app core.

## Strict full suite

`SLOPEPACK_STRICT_TESTS=1 uv run pytest -q --ignore=.claude tests` on this branch (merged with `main` after #320): **1882 passed, 6 skipped, 6 failed** (1 h 23 m).
`npm test` 582 passed; `ruff format --check` clean; `ruff check` had 4 long lines in `test_yard_paint.py`, fixed after the run.
The 5 other failures are in files this branch does not touch and were not run on `main` for comparison, so **I do not know whether `main` has them**:

- `tests/studio/test_adopt_journey.py` (2 tests): "Prepare for Studio" stays Queued, "Revision 1" never shows.
- `tests/studio/test_eave_journey.py` (2 tests): the eave confirmation is "not applied" and cannot be removed.
- `tests/viewer/test_yard_realistic.py::test_pavers_material_loads_its_ktx2_maps_and_draws` (1024 where 4 is expected) and
  `test_yard_realistic_post.py::test_sky_loads_samples_linearly_and_clear_restores_the_scene` (1024 where 8): the texture is already the real map, not the placeholder.
  The M5 report read the first four studio failures as load flakes at load average ~50; here a re-run alone repeated them, so they are not load.

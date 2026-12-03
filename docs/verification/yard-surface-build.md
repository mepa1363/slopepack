# Yard surfaces: Build and Plant (SURF-build)

Issue: #315. Branch: `yard/SURF-build-build-plant-surfaces`. Spec: `docs/YARD_DESIGNER_SPEC.md` §2, §6, §11 to §13; UI: `docs/YARD_DESIGNER_UI.md`.

## What is built

| Part | Where | Tested by |
|---|---|---|
| Build controller: ghost, snap, place, handles (one `update` per drag), Precise edit, remove | `viewer/src/yard/app/surfaces/build/controller.ts` | `viewer/tests/yard/surface-build.test.ts` |
| Plant controller: single, hedge, fill bed; spacing and density start from the species' mature spread | `surfaces/plant/controller.ts` | `viewer/tests/yard/surface-plant.test.ts` |
| Scene layers (objects, ghost, handles; instanced plants, grow-in, hedge line) | `build/layer.ts`, `plant/layer.ts` | Playwright journey |
| Tools: `place`, `edit` (handle grab), `plant` | `build/tools.ts`, `plant/tools.ts` | same |
| Panels: catalogue, ghost bar, selected object (TruthChip, Precise), design list, sound toggle; plant modes, Years and Month, sun map and sun-fit chip | `build/Panel.tsx`, `plant/Panel.tsx` | same |
| Sun map: lazy worker, one local solar day on the 15th of the chosen month, `inferred` | `plant/sun.ts` | `kernel/sunhours` tests (existing) |
| `setGrowIn(ids, k)` for the plant grow-in | `viewer/src/yard/render/vegetation.ts` | `viewer/tests/yard/vegetation.test.ts` |
| Journey: deck and hedge by pointer, undo, redo, reload (passes on forced WebGL 2, headless software GL) | `tests/studio/test_yard_build_plant.py` | itself |

Every change goes through `store.dispatch`. Undo, redo and selection pruning come from the app store, and the tests check that undo restores the exact document and clears the selection.

## Gates

| Gate | Result |
|---|---|
| Two options built with no typed numbers (§13.2) | **Pass in the journey** (`test_two_options_built_with_no_typed_numbers`: a deck in A, a new option B, a pergola in B, both found after reload) and in `surface-options.test.ts` (objects and plants carry the active option; one undo removes one action). Phone and hardware: `unknown`. |
| 200 plants inside the phone draw-call budget | **Laptop (headless CPU count): 14 draw calls for 200 plants** (one per form, plus trunks), from `vegetation.test.ts`. Phone: **unknown**, not measured on a phone (the phone bake-off is on hold). |
| Bundle budgets (`tests/viewer/test_bundle_budget.py`) | Pass. Heavy parts (builders, sun worker, kernel client) are dynamic imports. |

## Not done, and why

1. **House frame and snap edges are not on `ctx.ground`.** `ground.ts` adapts `ctx.ground` (terrain, origin, pick) but has no house footprint or parcel ring, so the grid is aligned to north and there is no edge snap yet (the snap maths and tests exist in `interact/snap.ts`). Needs `ctx.ground` (or the pack) to expose the house frame and segments; then `ground.frame` and `ground.segments` are the only change.
2. **Props and sounds.** `main` has no prop GLBs under `assets/` and `SOUNDS` is empty, so objects use the procedural builders and sounds stay silent behind the persisted mute (muted by default).
3. **Engine values.** The server returns `engine_values: {}`, so the deck floor level in Precise shows "Not known: the engine has not answered yet".
4. **Planting beds** are placed in Build; picking the bed item in Plant switches to fill-bed mode.
5. **Sun map** needs house footprints, roof height, tree crowns and latitude and longitude from the pack (`ground.sun`, a `SunInputs`). `ctx.ground` has none of these, so the toggle says "Not known" and does not run. The worker, the day and the chip are written and unit-tested only through the existing `kernel/sunhours` tests.
6. **Handle drags** show no live preview: the object changes on release (one `update`, one undo step). Still open.
7. Controller refusals now live in `copy.ts`. `setGrowIn` rewrites only the listed plants.
8. Defaults to confirm with the owner: hedge spacing = half the mature spread (min 0.3 m, 0.05 m grid); bed density = 1 / spread² plants per m².

## Review

The `reviewer` found 12 important issues in the first cut (grow-in on the wrong plants, all options drawn together, invisible rotate ring, pop pivot, GPU leaks, swallowed Enter, sun-day and chip logic, stale panel state, silent errors, ground arriving late). All 12 were fixed; the nice-to-have items left are 7 above, a per-frame cost in `setGrowIn` (full rewrite of the instances for 600 ms), and the duplicated `ground.ts` and tween helper (surfaces may not import each other).

## Found while wiring

- The WebGPU renderer (WebGL 2 backend) draws no `THREE.LineLoop` and logs an error every frame. The Studio object builders use loops for outlines, so Build converts each loop to a closed `Line` after `buildObjects`.
- A fresh project has no option. The first placement creates option A with a `set_option` op; this goes away when APP-02 owns options.
- The app shell has no width limit on `.yard-panel`: the Plant catalogue made it about 985 px wide and it covered the canvas, so both panels cap their own width (26 rem) and scroll.
- The panel sits over the canvas, so pointer events on it never reach the camera or tools; the journey drags in the free area.

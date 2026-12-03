# Yard surfaces: Build and Plant (SURF-build)

Issue: #315. Branch: `yard/SURF-build-build-plant-surfaces`. Spec: `docs/YARD_DESIGNER_SPEC.md` §2, §6, §11 to §13; UI: `docs/YARD_DESIGNER_UI.md`.

## What is built

| Part | Where | Tested by |
|---|---|---|
| Build controller: ghost, snap, place, handles (one `update` per drag), Precise edit, remove | `viewer/src/yard/app/surfaces/build/controller.ts` | `viewer/tests/yard/surface-build.test.ts` |
| Plant controller: single, hedge, fill bed; spacing and density start from the species' mature spread | `surfaces/plant/controller.ts` | `viewer/tests/yard/surface-plant.test.ts` |
| Scene layers (objects, ghost, handles; instanced plants, grow-in, hedge line) | `build/layer.ts`, `plant/layer.ts` | Playwright journey (blocked, see below) |
| Tools: `place`, `edit` (handle grab), `plant` | `build/tools.ts`, `plant/tools.ts` | same |
| Panels: catalogue, ghost bar, selected object (TruthChip, Precise), design list, sound toggle; plant modes, Years and Month, sun map and sun-fit chip | `build/Panel.tsx`, `plant/Panel.tsx` | same |
| Sun map: lazy worker, one local solar day on the 15th of the chosen month, `inferred` | `plant/sun.ts` | `kernel/sunhours` tests (existing) |
| `setGrowIn(ids, k)` for the plant grow-in | `viewer/src/yard/render/vegetation.ts` | `viewer/tests/yard/vegetation.test.ts` |
| Journey: deck and hedge by pointer, undo, redo, reload | `tests/studio/test_yard_build_plant.py` | itself |

Every change goes through `store.dispatch`. Undo, redo and selection pruning come from the app store, and the tests check that undo restores the exact document and clears the selection.

## Gates

| Gate | Result |
|---|---|
| Two options built with no typed numbers (§13.2) | **unknown.** Options need APP-02 (`state.active`, option create); until then both surfaces target option A. Placement itself needs no typed number. |
| 200 plants inside the phone draw-call budget | **Laptop (headless CPU count): 14 draw calls for 200 plants** (one per form, plus trunks), from `vegetation.test.ts`. Phone: **unknown**, not measured on a phone (the phone bake-off is on hold). |
| Bundle budgets (`tests/viewer/test_bundle_budget.py`) | Pass. Heavy parts (builders, sun worker, kernel client) are dynamic imports. |

## Not done, and why

1. **Playwright journey does not pass yet.** The surfaces read `ctx.ground` (`{origin, frame, segments, height(x, y), pick(e)}` in `build/ground.ts`) by shape. `AppContext` on `main` is only `{store, host}`, so Build says "The yard is not loaded yet" and the journey stops at the first Place. The app-core session is adding `ctx.ground`; the surfaces need only a one-line adapter when it lands. The journey is written and checked in and is expected to be run after that merge. The shape `ctx.ground` ends up with may differ from mine (for example `origin`, `frame`, `segments` and a `sun` input for the sun map are extras I need), so check `ground.ts` first.
2. **Props and sounds.** `main` has no prop GLBs under `assets/` and `SOUNDS` is empty, so objects use the procedural builders and sounds stay silent behind the persisted mute (muted by default).
3. **Engine values.** The server returns `engine_values: {}`, so the deck floor level in Precise shows "Not known: the engine has not answered yet".
4. **Planting beds** are placed in Build; picking the bed item in Plant switches to fill-bed mode.
5. **Sun map** needs house footprint and roof height, latitude and longitude from the pack (`ground.sun`). Without them the map says "Not known" and does not run.
6. **Handle drags** show no live preview: the object changes on release (one `update`, one undo step).
7. Controller error messages are English strings outside `copy.ts` (they reach the panel through the error line). A later pass can move them.
8. Defaults to confirm with the owner: hedge spacing = half the mature spread (min 0.3 m, 0.05 m grid); bed density = 1 / spread² plants per m².

## Review

The `reviewer` found 12 important issues in the first cut (grow-in on the wrong plants, all options drawn together, invisible rotate ring, pop pivot, GPU leaks, swallowed Enter, sun-day and chip logic, stale panel state, silent errors, ground arriving late). All 12 were fixed; the nice-to-have items left are 7 above, a per-frame cost in `setGrowIn` (full rewrite of the instances for 600 ms), and the duplicated `ground.ts` and tween helper (surfaces may not import each other).

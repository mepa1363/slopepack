# Yard app core verification (APP-01 to APP-04)

The composition root of the Yard Designer: `viewer/src/yard/app/`, mounted lazily in Studio at `?ui=yard`. Contract and flow: `docs/YARD_APP.md`.

## What is wired

| PR | What |
|---|---|
| APP-01 #309 (merged) | `route.ts` (`?ui=yard`), surface registry (one surface per verb, reserved keys, glob over `surfaces/*/index.ts`), store over Sync, key router, HUD shell, example surface `light`, lazy chunk. |
| APP-03 #319 (merged) | `ctx.ground` (`terrain`, `gpuTerrain`, `origin`, `camera`, `pick`, `setSun`); viewport draws terrain, Orbit/Plan/Walk rig, one sun with a shadow map, post (ink, GTAO by tier); pack and terrain load; pointer router with capture, pointercancel, primary pointer only. |
| APP-02 #323 | Option ribbons (create, duplicate, rename, delete, switch as `set_option` ops), save status, Sync `onChange` into the store, starters offer (M6-03) with a controller that drops stale cards, local-day op dates. |
| APP-04 | Journey test and this report. |
| #320 | Removes a `.venv` symlink that #319 committed by mistake. |

## Journeys proven (Playwright, forced `?renderer=webgl`, strict mode)

`tests/studio/test_yard_app.py`: mounts with 6 verbs and a WebGL 2 canvas with the example layer; key 5 opens Light; Studio without the flag never loads the app; orbit moves the camera; sun time raises the altitude (noon above 16:00 at the solstice); a ground pick returns projected metres; a new project offers three starters and the chosen one survives a reload; one undo removes the whole starter and that is saved; options created and switched survive a reload; the whole loop (open, orbit, sun, edit, undo, redo, reload, undo again) with no page errors.

Node (`viewer/tests/yard/app-*.test.ts`): route, registry, keys and pointers, store (exact state, selection pruning, Sync-driven changes), options, starters, offer controller, ground pick (east 705003, north 5659007, h 1.4 at the canvas centre, also at 2x exaggeration), autosave across a reload (debounce, offline queue, undo saved).

## Measured

- First-frame set 295,503 B gzip (limit 308,000; main without the app 294,847). The app chunk is lazy: `mount` about 30 kB, `rig` 11.8 kB, `raycast` 15 kB (limit 200,000 each). A static import of the picking module through `exaggeration.ts` had made the first frame 310,684 B; `ground.ts` takes `pickGround` by injection and `test_yard_app_layering.py` guards it.
- Node tests 595 pass; related pytest (layering, copy, budget, rule wording, Playwright) pass on each branch. The full strict suite (45+ minutes) was not run on these branches.

## Differences from the plan

- The viewport is the app's own, built from the renderer adapter, loop, rig and post; `scene3d.ts` is untouched (Studio's contractor view is unchanged). Studio's Make-slopes-easier control, camera switch buttons and labels are not in the yard viewport yet.
- A new project has no options: the engine offers starters for A and "New option" creates A.
- Starters are offered only after the app's edits reached the engine (the engine reads its own copy of the design).

## `unknown`

- Hardware budgets (laptop and phone frame time, memory): not measured. Headless software GL gives no pass. The owner's M1 laptop (headed) can give a laptop number through `scripts/measure_perf.py`.
- Context-loss recovery, labels (CSS2D), look toggle, exaggeration control and camera switch UI in the yard viewport: not wired.
- Surfaces other than the example `light`: the surface sessions plug into the registry.

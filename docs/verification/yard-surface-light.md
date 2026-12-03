# Yard app: Light surface verification (SURF-light, issue #313)

Wires the Light verb into the Yard app (`viewer/src/yard/app/surfaces/light/`). Nothing here called fal or any image
API: the node tests use a fake engine; the Make it real browser test removes `FAL_KEY`; the timebar and Make it real browser tests
check every request goes to the Studio's own origin. There are no owner photos in this work.

## What is wired

| Part | Where | State |
|---|---|---|
| TimeBar (date, 06:00-21:00) to sun | `controller.ts`, `hud/timebar.ts`, `ctx.ground.setSun` | Wired. The TimeBar calls the viewport's `setSun` (suncalc 2.1.4 at the lot's lat/lon from the pack origin, EPSG:2955 only; one directional light and one shadow map, intensity 0 below the horizon). Light owns no light of its own. |
| Stylized / Realistic toggle | `controller.ts` over `render/look.ts`, `hud/look-toggle.ts` | Wired, default Stylized. Realistic code (`materials/realistic.ts`, `sky.ts`) is a dynamic import. The sun rig is not touched by the look (test: rig snapshot equal before, in and after). |
| Make it real | `make-real-client.ts`, `MakeItReal.tsx`, `hud/make-it-real.ts` | Client, confirm dialog (price from the engine), consent box, budget gate, job polling, "AI impression" pill. **Cannot run end to end in the app** (see Deviations). |
| Photo overlay | `photo-client.ts`, `PhotoPanel.tsx`, `hud/photo-overlay.ts` | Upload and EXIF lens are wired. The pose solve and the drawn overlay are **not reachable** (see Deviations). The held-out gate is now also applied in the browser model. |

Time, look, pictures and photos are view state, so Light calls `ctx.store.dispatch` never. It edits no shared file
(`surface.ts`, `viewport.ts`, `mount.ts`); the light surface's example `probe` tool is removed.

## Tests, exact answers

- `light-sun.test.ts`: the TimeBar's date and minutes reach `setSun` unchanged (`2026-06-21|810`) and ask for a frame; the
  reading is the sun's own altitude and azimuth bit for bit; 21 Dec 06:00 is `below`, 21 Jun 06:00 is `low`; no place gives no reading.
  (suncalc vs NOAA is `sun.test.ts`.)
- `light-look.test.ts`: stylized at start; the look never calls `setSun` and the scene light is unchanged both ways;
  a failed load rejects and keeps stylized; the low tier's post list has neither `traa` nor `ssr` in either look.
- `light-make-real.test.ts` (fake engine, fake pass source): a request leads to confirm with price `$0.05` and 9 left,
  call log `GET make-real, GET project, POST prepare`; **no pictures left: the log is exactly `GET make-real`** (no
  prepare, no run); engine off: same; no passes: same; "try another" prepares with sample 1 and the panel resets to idle first (reducer sequence test); run sends
  `acknowledged: true`; a record whose role is not `illustrative` is refused.
- `photo-overlay.test.ts`: `inferred` with held-out 12 px over a 10 px gate is `unknown`; null held-out is `unknown`;
  3.24 px of 10 draws and reads "Held-out error 3.2 px; the limit is 10.0 px."
- Watermark region: covered by the existing `tests/studio/test_make_real.py` pixel test (`pill_box(1024, 768)`); no new test.
- Playwright (`tests/studio/test_yard_light.py`, `?renderer=webgl`, strict): TimeBar moves the sun (altitude 61.5-63 at
  13:30 on the solstice, lower at 16:00, "below the horizon" at 06:00 on 21 December); the look toggle is off at start
  and a failed realistic load is said and leaves it off; Make it real sends no `prepare` or `run` when the service is
  off, when the budget is 0, and when passes are missing; a JPEG without EXIF uploads and the pose stays `unknown` with
  no path and no "Illustrative" pill. The time-bar and Make it real tests also assert every request goes to the Studio origin.

## Deviations and `unknown`s (read these)

1. **The price dialog is not reachable in the browser.** It needs depth and object passes drawn from the viewport's
   camera (`render/passes.ts`, ADR 0029 M7 D17), which are not built and need the owner's OK. In the app, Make it real
   says so and sends nothing. The dialog, price and budget gate are proven in node with a fake pass source and fake engine.
   The Playwright journey therefore does not show the dialog.
2. **The look cannot load realistic assets in the app**: `ctx.ground` offers no renderer, which KTX2 loading needs. The toggle says the realistic look did not load and stays Stylized (the Playwright test asserts this). Fix: publish the renderer (or a look hook) on `ctx.ground`; then the dynamic imports in `controller.ts` work as written. Shadow pixels are proven by the yardtest harness (`test_yard_shadow_pixels.py`); the app test checks that the viewport's sun altitude follows the TimeBar.
3. **The app's post pipeline is Stylized only** (ink, GTAO by tier), so TRAA and SSR are not drawn in the Realistic look. "Low never has TRAA or SSR" is enforced by `post-plan.test.ts` and re-asserted here.
4. **Photo overlay**: matching points need picking on the 3D ground (`ctx.ground.pick`), so no pose call is made and
   no overlay is drawn. The status shown is `unknown` with the reason. The overlay path code is the existing pure model.
5. `expected_revision` for prepare and run is read from the project JSON (`revision`). Whether it is the same counter
   as the design Sync revision is not checked against a live engine. The option is fixed to "A" (the store has no active option).
6. The HUD pill ("AI impression, not to scale") and the pixel watermark text differ (M7 D19, owner to pick).
7. The date control is the three study dates of UI §5.10, not a month slider as spec §7.2 words it.

## Gates

| Gate | Verdict |
|---|---|
| M7: held-out error <= 10 px per 1600 px on the owner's photos | **`unknown`**. No owner photos here; no pose was solved from the app. |
| M7: any live fal call, price, quality | **`unknown`**. Never called. |
| M9: owner toggles Stylized and Realistic; shadow study identical across looks | Rig identical across looks in node. **`unknown` on screen**: shadows and realistic assets do not draw in the app yet (deviation 2). |
| Phone and hardware budgets | **`unknown`**. Not measured on hardware. |

## Test runs

- Strict full suite on the branch before the last merge of `main` (`d17ed20` plus main as of then): **1880 passed, 6 skipped, 6 failed** (1h25m). The same six fail identically on a clean `origin/main` checkout (re-run alone, 6 of 6): `test_adopt_journey.py` (2), `test_eave_journey.py` (2), `test_yard_realistic.py::test_pavers_material_loads_its_ktx2_maps_and_draws` and `test_yard_realistic_post.py::test_sky_loads_samples_linearly_and_clear_restores_the_scene` (the last two expect placeholder textures, 4 px and 8 px; the real 1k assets from M9-04 (#311) now load, 1024 px). None touches this change.
- After merging `main` again (compare surface, app options): `npm test` 632 pass, `npm run typecheck`, ruff check and format clean, `test_yard_light.py` and `test_yard_app.py` 12 passed, `test_hud_copy`, `test_yard_app_layering`, `test_bundle_budget` pass. The strict suite was not re-run after that last merge.
- `ctx.ground`'s `probe` tool and its panel half were removed from the Light example, and the pick half of `test_the_sun_time_changes_the_sun` with them; `ground.pick` is no longer exercised by an app test until another surface uses it.

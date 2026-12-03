# Yard app: Light surface verification (SURF-light, issue #313)

Wires the Light verb into the Yard app (`viewer/src/yard/app/surfaces/light/`). Nothing here called fal or any image
API: the tests use a fake engine, the Studio server with the key variable removed, and a check that every request goes
to the Studio's own origin. There are no owner photos in this work.

## What is wired

| Part | Where | State |
|---|---|---|
| TimeBar (date, 06:00-21:00) to sun | `sun-rig.ts`, `controller.ts`, `place.ts`, `hud/timebar.ts` | Wired. One `DirectionalLight` aimed with `aimLight` from suncalc 2.1.4 at the lot's lat/lon (pack origin, EPSG:2955 only). Below the horizon the intensity is 0 (the light is never hidden). The map size follows the tier. |
| Stylized / Realistic toggle | `controller.ts` over `render/look.ts`, `hud/look-toggle.ts` | Wired, default Stylized. Realistic code (`materials/realistic.ts`, `sky.ts`) is a dynamic import. The sun rig is not touched by the look (test: rig snapshot equal before, in and after). |
| Make it real | `make-real-client.ts`, `MakeItReal.tsx`, `hud/make-it-real.ts` | Client, confirm dialog (price from the engine), consent box, budget gate, job polling, "AI impression" pill. **Cannot run end to end in the app** (see Deviations). |
| Photo overlay | `photo-client.ts`, `PhotoPanel.tsx`, `hud/photo-overlay.ts` | Upload and EXIF lens are wired. The pose solve and the drawn overlay are **not reachable** (see Deviations). The held-out gate is now also applied in the browser model. |

Time, look, pictures and photos are view state, so Light calls `ctx.store.dispatch` never. It edits no shared file
(`surface.ts`, `viewport.ts`, `mount.ts`).

## Tests, exact answers

- `light-sun.test.ts`: the TimeBar's 16:00 on 2026-06-21 gives bit-equal `toThreeDirection(sunDirection(localToUtc(...)))`;
  within 0.1 deg altitude and 0.5 deg azimuth of the NOAA row; 2026-12-21 06:00 is `below` with intensity exactly 0;
  the light's direction equals `toward` to 1e-9; shadow map 1024 (low) and 2048 (medium); non-EPSG:2955 origin has no place.
- `light-look.test.ts`: stylized at start with nothing loaded; rig snapshot identical across the look switch both ways;
  a failed load rejects and keeps stylized; the low tier's post list has neither `traa` nor `ssr` in either look.
- `light-make-real.test.ts` (fake engine, fake pass source): a request leads to confirm with price `$0.05` and 9 left,
  call log `GET make-real, GET project, POST prepare`; **no pictures left: the log is exactly `GET make-real`** (no
  prepare, no run); engine off: same; no passes: same; "try another" prepares with sample 1; run sends
  `acknowledged: true`; a record whose role is not `illustrative` is refused.
- `photo-overlay.test.ts`: `inferred` with held-out 12 px over a 10 px gate is `unknown`; null held-out is `unknown`;
  3.24 px of 10 draws and reads "Held-out error 3.2 px; the limit is 10.0 px."
- Watermark region: covered by the existing `tests/studio/test_make_real.py` pixel test (`pill_box(1024, 768)`); no new test.
- Playwright (`tests/studio/test_yard_light.py`, `?renderer=webgl`, strict): TimeBar moves the sun (altitude 61.5-63 at
  13:30 on the solstice, lower at 16:00, "below the horizon" at 06:00 on 21 December); the look toggle is off at start
  and a failed realistic load is said and leaves it off; Make it real sends no `prepare` or `run` when the service is
  off, when the budget is 0, and when passes are missing; a JPEG without EXIF uploads and the pose stays `unknown` with
  no path and no "Illustrative" pill. All requests go to the Studio origin.

## Deviations and `unknown`s (read these)

1. **The price dialog is not reachable in the browser.** It needs depth and object passes drawn from the viewport's
   camera (`render/passes.ts`, ADR 0029 M7 D17), which are not built and need the owner's OK. In the app, Make it real
   says so and sends nothing. The dialog, price and budget gate are proven in node with a fake pass source and fake engine.
   The Playwright journey therefore does not show the dialog.
2. **The viewport has no renderer, camera or terrain for Light to use** (`AppContext` is `{store, host}`). Light reads
   them optionally from `ctx.ground` once the app core publishes it, and needs `ctx.ground.renderer` for two things:
   `shadowMap.enabled` and KTX2 loading for the realistic look. Until then the sun is aimed and the light casts, but
   **no shadow is drawn** (no renderer flag, no casters or receivers in the app yet) and the realistic look says it
   did not load. Shadow pixels remain proven only by the yardtest harness (`test_yard_shadow_pixels.py`).
3. **No post pipeline in the app viewport**, so TRAA, SSR, GTAO and SMAA are not drawn in either look. "Low never has
   TRAA or SSR" is enforced by `post-plan.test.ts` and re-asserted here, but it is trivially true in the app today.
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

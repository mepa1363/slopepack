# Yard Designer M7 verification (Make it real, photo overlay)

Three tasks: M7-01 #255 (merged), M7-02 #268 (merged), M7-03 #271 (open). Nothing here was run against a live image service, and there are no owner photos in this work.

## What is built

| Task | What |
|---|---|
| M7-01 | `image_providers`, `fal_images`, `render_controls` and (a deviation from the ADR 0029 schedule) `image_experiments` leave the frozen list; the four sit in `ALLOWED_UNFROZEN`. The negative boundary test is unchanged and still fails as designed. |
| M7-02 | `slopepack.png` and `slopepack.watermark` (no Pillow); `studio/make_real.py`; routes `GET /make-real`, `POST /make-real/prepare`, `POST /make-real/run`, `GET /make-real/images/<sha>.png`; fal FLUX depth adapter path; `Budget.remaining`; the panel's state machine (`viewer/src/yard/hud/make-it-real.ts`). |
| M7-03 | `slopepack.camera` (Camera and `project_to_pixel` moved, re-exported by `scene_contract`), `slopepack.exif`, `slopepack.photo_pose`, `studio/photos.py` with `/photos` routes, `viewer/src/yard/hud/photo-overlay.ts` (pure model). |

## Plan tests, exact answers

- **Budget exhausted, no network:** `test_an_exhausted_budget_refuses_the_request_with_no_network_call` first spends 50,000 of an 80,000 budget, then the second request is refused (`image_budget`) before the provider factory is called; the transport fails the test on any request. Consent missing gives `image_consent` the same way.
- **Record binds inputs:** the stored record has the camera sha256 (of the canonical camera JSON), the draft digest, every pass sha256 from `render.json`, the depth control sha256, the prompt sha256, the request sha256 and the cost. Role is `illustrative`.
- **Watermark pixel test:** the corner box `pill_box(1024, 768) == (16, 722, 366, 752)` holds only ink and paper pixels, identical for a white and a black picture; paper pixel count equals the font bit count times scale squared; pixels outside the box are unchanged; the file carries iTXt `Comment` and `slopepack:role`.
- **Never feeds checks or exports:** revision and draft digest unchanged after a run; no `make_real` or `.png` name in `delivery.PUBLIC_FILES`.
- **Synthetic camera:** `pinhole_camera` plus `project_to_pixel` reprojects known points within 1e-6 px (the plan needs under 0.5 px). The 6-parameter solve recovers the eye within 1e-6 m and the forward vector within 1e-9; the 7-parameter solve recovers the focal length within 1e-4 px; with fixed ±0.3 px noise the rms is under 0.5 px and the status is `inferred`.
- **ADR 0026 unknown cases:** 4 pairs, 5 collinear pairs, coplanar points with an unknown focal length, an ultra-wide lens (EXIF or fitted), and one pair moved by 60 px (held-out error over the gate) all return `unknown` with a reason. `gate_px(4032, 3024) == 25.2`.

## Gate verdicts

| Gate | Verdict |
|---|---|
| ADR 0026 held-out error at most 10 px (per 1600 px long side) on the owner's photos | **`unknown`**. There are no owner photos in this work or in CI, so the gate has not been run. Only synthetic cameras were tested. The owner runs it and records the result here with the commit SHA. |
| Any live fal call (price, payload, quality) | **`unknown`**. Never called. The endpoint id `fal-ai/flux-pro/v1/depth`, the payload fields, the 50,000 microdollar price and the 500,000 microdollar project budget are written from the plan and are not checked against fal. |
| Hardware budgets for pass capture | **`unknown`**. Pass capture is not built, so nothing was measured. |

## Test runs

- M7-02 (merged with main at the time), full strict suite, one run on a loaded machine: 1617 passed, 6 skipped, 4 failed (1h16m). The four failures were Playwright journeys: `test_adopt_journey.py` (2 tests) and `test_eave_journey.py` (2 tests). Re-run alone on a quiet machine, those four pass on `origin/main` (4 of 4), and the eave tests also pass on the M7-03 tip. They are load timeouts, not caused by M7. The skips: Blender is not set (2) and no usable WebGPU in this Chromium (4).
- M7-03 tip (`8c53183`, which contains M7-01 and M7-02 and main as of then), full strict suite on a quiet machine: **1732 passed, 6 skipped, 0 failed** (54 min). The same four skips as above.
- Viewer: `npm test` and `npm run typecheck` pass on each branch; ruff check and format are clean.

## Behaviour changes to know

- `FalImageProvider` has a FLUX depth endpoint; `allow_live_nano` is the existing switch that lets any fixed-price endpoint make a live call, so it is the one flag that lets FLUX go live.
- `slopepack.camera` now owns Camera; imports of `scene_contract.Camera` still work and are the same object.
- Photos are stored under `.studio/photos`, never in a delivery and never read by a step or check.

## Open

- **Browser pass capture is built (SURF-makereal; this line was the gap)** at `viewer/src/yard/render/passes.ts` (lazy; pure half `passes-pure.ts`), tested with exact answers on WebGL 2 in headless software GL (`tests/viewer/test_yard_passes.py`, `tests/studio/test_yard_light.py`). **Unknown:** WebGPU readback row order and float render targets on real devices, `EXT_color_buffer_float` on phones (a failure says so and sends nothing), and the quality of a live picture. It refuses Plan (orthographic) and height exaggeration other than 1. It was: the capture of depth in metres and object ids rendered from the current camera on both backends, plus the conversion of the three.js camera to the `Camera` model. Without it Make it real cannot be used from the viewer. ADR 0029 D17 records that passes come from the browser, not `render_three`, and needs the owner's OK.
- **The Make it real panel (Solid) and the photo overlay view are not built.** The state machine and the overlay model are pure and tested but nothing renders or calls them. The design is therefore **not yet drawn over a photo** in the viewer, and there is no point-pairing UI (click the photo, then click the model).
- "Try another picture" must call prepare again with `sample + 1`; the reducer returns to `confirm` with the old request, which would only return the cached picture.
- No HTTP-level tests for the three Make it real routes (request models and the functions are tested); no end-to-end test of an inferred `/photos/<sha>/pose` against a built Studio.
- The job cancel token is not passed into the provider call, so cancelling does not stop an in-flight request.
- Photo outlines are drawn at ground level (and stamp level); terraces and walls from `features`, and plants, are not drawn (the response says so in `omitted`).
- A 7-parameter pose solve with a point far behind the camera can take about 7 s.
- The project budget changes: `PROJECT_BUDGET_MICROUSD` is a placeholder; the stored cap follows it.
- Spec §11 now names the role `illustrative`; the HUD pill text ("AI impression, not to scale") differs from the pixel watermark text ("AI impression — not to scale"); owner to pick one.

M8 is not started.

**SURF-makereal notes.** The data pass keeps each source material's `positionNode`, so the terrain (heights only in `positionNode`) is drawn at its true height (`test_displaced_ground_is_drawn_at_its_displaced_height`). The capture is always 4:3 at the view's vertical field of view, so on a portrait phone the picture frames differently from the screen. Handles, lines and points are hidden in the clay and data passes.

**SURF-photo notes.** The Light panel shows the photo with numbered spots, an Undo and a Match button. Pairing is a pointer tool (`light-pair`): armed by a tap on the photo, completed by one tap on the ground (it keeps the camera still; Escape drops the waiting spot). Heights sent are the pick's height plus the pack origin height (CGVD2013, as in the pack). Unknown: pose error on real photos (ADR 0026 gate, 10 px), touch use on a phone, EXIF orientation handling.

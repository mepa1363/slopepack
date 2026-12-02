# Yard Designer M0 gate report

Date: 2026-12-01 to 2026-12-02. Plan: [YARD_DESIGNER_PLAN.md](../YARD_DESIGNER_PLAN.md) M0.

## Verdict: the M0 gate is NOT passed

The code for all seven tasks is built, tested and in review. The gate has four conditions, and
two of them need the owner:

| Gate condition | Status |
| --- | --- |
| The bake-off recorded | **Not done.** The page and harness are ready; the runs on a real laptop, an iPhone on iOS 26, an Android 13 phone and an older iPhone are the owner's. Every row is `unknown`. |
| The backend decided | **Not done.** Depends on the bake-off. `DEFAULT_CHOICE` in `adapter.ts` is `auto` (WebGPU, falling back to WebGL 2) until then. |
| Budgets locked in ADR 0029 | **Not done.** Provisional budgets are enforced; locking at measured + 10 % needs the device numbers. |
| Nothing regressed | See the last section. |

## Pull requests (a stack: each is based on the one before)

| Task | PR | What |
| --- | --- | --- |
| M0-01 | #135 | Docs: CLAUDE.md and HOMEOWNER_PLAN point at the Yard Designer plan; link test |
| M0-02 | #137 | three r170 to r187; temporary bundle ceiling; RGB and clay goldens re-baselined |
| M0-03 | #139 | gzip bundle budgets from the Vite manifest (retires the raw three ceiling) |
| M0-04 | #141 | WebGPU renderer adapter, on-demand loop, Studio scene on both; hatch and spot heights rebuilt |
| M0-06 | #143 | Quality tiers and adaptive DPR |
| M0-07 | #145 | stats-gl and Inspector behind `?debug=perf`, development builds only |
| M0-05 | #147 | Bake-off page and harness (no hardware verdict) |

Merge in that order. Each PR was opened against the one before it, so retarget to `main` as the
earlier ones merge.

## Measured

Bundle (Studio, gzip level 9, from `tests/viewer/test_bundle_budget.py -s`):

| Point | Initial set | Lazy chunks |
| --- | --- | --- |
| M0-03, before the renderer change | 184,133 B (entry 39.7 kB, three 144.5 kB) | scene3d 5.5 kB |
| M0-04 and after | 101,438 B | three-webgpu 166,555 B; scene3d 6,720 B; small three chunk 4,362 B |

Budgets: initial 300,000 B (provisional), each lazy chunk 200,000 B. The first 3D frame needs the
initial set plus scene3d and three-webgpu: about 278 kB gzip.

Golden renders (M0-02): at r187 the depth, object-id, semantic-id, valid and edges hashes are
identical to the committed goldens. Only RGB and clay changed, because of r187's shadow path and
the shadow bias added in #93, which was never baselined (the old PNGs show shadow acne).

Frame loop and DPR (exact-answer tests): three `invalidate()` calls in one tick draw one frame;
one second idle draws none. Frame times `[40 ms x 30, 12 ms x 120]` step the ratio down at frame
30 (1.75 to 1.5) and up at frame 150, and nothing else. A frame-count reading of "never
oscillating within 2 s" was needed (see PR #143).

**Not measured, and why:** orbit fps, first-render time on a phone, GPU memory, and any WebGPU
number. The only browser here is headless Chromium with software WebGL (SwiftShader), which
draws the bake-off at about 0.6 fps. That is `unknown` by the harness's rule. The Studio
screenshots below were taken on the WebGL 2 backend in both cases: this machine has no WebGPU
adapter, so `auto` fell back. **The WebGPU backend has not been run anywhere.**

## Screenshots

Studio 3D view through the adapter (software WebGL, headless):

- ![desktop, forced WebGL](yard-m0/studio-desktop-forced-webgl.png)
- ![desktop, automatic (fell back to WebGL 2)](yard-m0/studio-desktop-auto.png)
- ![390 x 844, forced WebGL](yard-m0/studio-390x844-forced-webgl.png)
- ![390 x 844, automatic](yard-m0/studio-390x844-auto.png)

The 390-wide frames show Studio's existing narrow layout (Studio is desktop-first for editing);
nothing in M0 changes it.

The estimate hatch (marks unmeasured heights) and 7 px spot heights, rebuilt as node materials
because WebGPURenderer ignores `onBeforeCompile` and draws 1 px points. Plain and instanced
meshes both stripe; the solid box stays solid:

- ![hatch and spots](yard-m0/hatch-and-spot-heights.png)

The bake-off scene (terrain, house, 200 plants, 50k TSL grass blades, shadow map):

- ![bake-off scene](yard-m0/bakeoff-scene.png)

## What the owner needs to do or decide

1. **Run the bake-off** on the four devices. Commands and the results table are in
   [yard-bakeoff.md](yard-bakeoff.md). WebGPU on a phone needs https or `adb reverse`.
2. **Decide**: (a) a synthetic slope is used, not the owner's lot terrain; (b) the comparison is
   WebGPURenderer on WebGPU against its own WebGL 2 backend, not the classic `WebGLRenderer`;
   (c) GPU memory cannot be read from the page, so the 10 % memory rule needs another source.
3. **Confirm scope**: only Studio's scene moved to the new renderer. The packaged viewer
   (`src/main.ts`) and the golden renderer (`spatial-renderer.ts`) stay on `WebGLRenderer`
   because they use `readPixels`, local clip planes and `ShaderMaterial`. Spec §9.4 says phones
   get "the same renderer" through the packaged viewer, so moving it needs a task (M2-09 is the
   natural home).
4. **Bundle budget meaning**: lock the 300 kB at the initial set (101 kB) or at everything the
   first 3D frame needs (278 kB).

## Known gaps

- The adapter test was written together with its module (the loop, legacy, tiers, budget and
  harness tests were each run failing first).
- The hatch is checked by node tests and a one-off visual harness, not by an in-repo pixel test;
  the synthetic lot has no house.
- Context-loss recovery is tested on the WebGL 2 path only; a lost WebGPU device cannot be
  simulated in Playwright.
- The tier numbers have no consumers yet; only the pixel ratio takes effect.
- `?debug=perf` shows the tier line in production builds; stats-gl and the Inspector are
  development-only.
- `npm test` is not run by CI. Only the node tests wrapped by pytest are. (Follow-up.)

## Regressions

Full suite on the final stack tip (strict mode, so a skip would fail): **1203 passed, 2 skipped, 0
failed** in 34 minutes. Viewer typecheck clean, `npm test` 78 passed, `npm run build` succeeded,
ruff check and format clean. The one warning is an existing PendingDeprecationWarning in
`tests/test_check_volumes.py`. Two Playwright journey tests flaked once each under load in earlier
full runs (`test_eave_journey`, `test_adopt_journey`) and passed alone; neither failed in the final
run. The contractor path (`slopepack run`, Studio journeys) is covered by that suite.

Initial set at the tip: 101,439 B gzip; lazy: three-webgpu 166,555 B, scene3d 7,400 B, small
three chunk 4,362 B.

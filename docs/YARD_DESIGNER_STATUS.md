# Yard Designer: status

Written 2026-12-04 against `main` at the merge of PR #345, plus the redo-during-undo save fix.
Every row was checked against the merged
PRs and the code. Where nothing could be measured the row says `unknown`. Specification:
[YARD_DESIGNER_SPEC.md](YARD_DESIGNER_SPEC.md) (its last section lists what changed from the first
version). Plan: [YARD_DESIGNER_PLAN.md](YARD_DESIGNER_PLAN.md). Decisions and approvals:
[ADR 0029](adr/0029-yard-designer-stack-and-budgets.md) and [ADR 0030](adr/0030-design-op-log.md).
Per-milestone reports are in `docs/verification/yard-m*.md`. They were written before some of their
PRs merged: where a report and this page disagree on a PR state, this page is right.

## The short version

- **The Yard app is mounted at `?ui=yard`.** PR #309 (APP-01) added the lazy chunk (`viewer/src/yard/app/`,
  described in [YARD_APP.md](YARD_APP.md)): store, document sync, renderer, frame loop, header and verb rail.
  The viewport draws terrain, one sun, Orbit/Plan/Walk and post (APP-03, #319). Option ribbons, starters
  and save status are in the app (APP-02, #323). Journey tests are in `tests/studio/test_yard_app.py`
  (APP-04, #326). Labels and context-loss recovery are not in the viewport. `saved` means the server log
  matches the cursor; a redo during an in-flight undo stays `saving` and survives a reload.
- Studio's ordinary 3D view is still the old Studio screen with Yard parts mounted in it (renderer,
  cameras, sun, terrain, banded shading, height exaggeration, deck builder).
- The six verb surfaces are mounted: Shape (#339), Build and Plant (#336, #338), Paint (#328), Light
  (#329; Realistic look #341; photo overlay #345), and Compare (#325). Grass, the reality page, and the
  TypeScript builders for fence, pergola and fire pit are not in those surfaces. Pixel tests run on
  headless WebGL 2.
- The server side is more complete than the client: the design op log, starters, chat proposals,
  Make it real and photos have HTTP routes in `src/slopepack/studio/server.py`. Built and HTTP-tested;
  the only one a Studio page calls today is `/chat` (it already compiles to design ops, M1-07), and
  the `?ui=yard` app calls the design routes through Sync.
- **No phone has been measured.** Every phone budget is `unknown`.

## Built, per milestone

"Wired" means a running page uses it today (the `?ui=yard` app counts, and is named). "Model" means tested code that no page mounts.

| Milestone | PRs on `main` | What | State |
| --- | --- | --- | --- |
| M0 renderer and budgets | #135, #137, #139, #141, #143, #145, #147, #148, #150; also #166, #168, #170 | three r187; gzip budgets; WebGPU adapter with WebGL 2 fallback; on-demand frame loop; quality tiers and adaptive DPR; `?debug=perf`; bake-off page and harness; hatch pixel test; device-loss recovery | **Wired** into Studio's 3D scene. **Gate not passed:** the phone runs are on hold, the backend default is not decided. |
| M1 document and ops | #158 to #164 | `schema/design_ops.schema.json`; Draft v3 and migration; apply in Python and TypeScript with parity fixtures; `History` and `optionView`; op-log API (ADR 0030); client sync; chat compiles to ops | Server routes built and HTTP-tested. The TypeScript client (`yard/doc`, `yard/engine`: `History`, `Sync`) is **wired** into the yard app; the Studio screens do not use it. Studio's chat panel already compiles to design ops (M1-07). |
| M2 scene, cameras, HUD parts | #191, #199, #211, #213, #215, #217, #219, #221, #223, #225, #227, #229, #231, #277, #282, #287, #290, #293, #305 (report #232) | material registry; GPU terrain with BVH raycast; copy and formatters; sun and time bar; `slopepack serve --lan`; massing port; Orbit, Plan and Walk cameras; measure maths; TruthChip and labels; HUD shell; post pipeline with 2 px selection outline; section faces; render-only height exaggeration; banded shading; ink outline | **Wired** in Studio: the legacy material upgrade with banded shading (`render/legacy.ts`, `bands.ts`), GPU terrain, sun and time bar, cameras (#293), exaggeration, massing. **Models:** the MaterialRegistry (Studio uses only its `textureRes`), TruthChip, labels, measure, section faces. Post (GTAO and the ink outline, a lazy import after the first frame) is **wired** into Studio since #305; the other post nodes (SMAA, TRAA, SSR) are not. The HUD shell is used by the yard app. Fonts are the #334 woff2 files. |
| M3 Shape (grading) | #200 to #209, #259, #263, #266 | kernel worker; terrace, batter, cut and fill, wall check, steps, path, berm and swale in Python (authority) and TypeScript (preview); wall and step solids (manifold, lazy worker); overlays; Shape pad logic | **Stamps in the document and engine** (M3-11a, #297; PRs #327, #333) and **the Shape surface** (M3-11b, #335): draw a level terrace, set its level and edges, rough-sketch, overlays, engine-checked chips. The terrace and concept brush are saved and checked; steps, path, berm and mound have no tool. Preview on the main thread; level handle in the panel; latency `unknown`. The gate has run on the synthetic lot only. |
| M4 Build and Plant | #193, #196, #197, #233, #261, #264, #265, #272, #274, #275, #276, #279 (report #280); surfaces #336, #338 | object kinds (engine); 41 species and growth curve; plant placement ops; deck builder; ghost and snapping; handles and Precise; sun hours; years slider; juice and sounds; catalogue drawer; asset pipeline | **Wired** for a deck and plants in the yard app (#336, #338). Studio's deck uses the new deck builder (`studio/objects3d.ts`). Fence, pergola and fire pit still have no TypeScript builder. |
| M5 Paint and Draw | #189, #190, #192, #253, #260, #267, #273, #289; surface #328 | paint raster op; freehand `createInk` and correction report; drawn patio and lawn become ops; wind with idle pause; splat and triplanar; near-field grass; bake-off `?grass=yard` | The Paint surface (#328) is **wired** in the yard app. Grass and wind stay models; wind and idle events are not on the loop. |
| M6 Options, starters, chat | #252, #254, #257, #262, #269 (report #270); app #323, #325 | option ribbons; Compare table with wall totals; three starter layouts; chat with a pending diff; history scrubber | **Wired** in the yard app: ribbons, starters and save status (APP-02, #323); Compare, chat and the history scrubber (#325). |
| M7 Make it real, photo | #255, #268, #271 | unfreeze of the image modules; passes, prompt, fal FLUX depth adapter, watermark, budget gate; EXIF intrinsics and pose solve | Server routes built and HTTP-tested (`/make-real`, `/photos`); no page calls them. The Light panel has the Make it real panel and the browser pass capture (SURF-makereal; WebGL 2 tested, device readback `unknown`); the photo view and point pairing are built (SURF-photo): tap a spot on the photo, then the same spot on the 3D view, five times, then Match; the engine's status alone decides whether the design is drawn. Tested end to end only to an `unknown` answer (flat synthetic lot, no EXIF); an `inferred` overlay is covered by the pure `overlayModel` tests, not by a browser run. The photo is shown with `image-orientation: none` (the raw pixel grid the solve uses), so a rotated phone photo looks sideways. The matching error on the owner's photos stays `unknown`. |
| M8 Reality | #281, #286, #298 | fitted LiDAR scan layer (4-parameter fit); splat reality view on Spark 2.4.0 as its own page | Scan layer **wired** into Studio and the packaged viewer. The reality page is a separate build; nothing links to it. |
| APP yard app | #309, #319, #320, #323, #326 | `?ui=yard`: registry, store, Sync, viewport, shell ([YARD_APP.md](YARD_APP.md)); ground, cameras, sun, post; options, starters, save status; journey tests | **Wired.** Labels and context-loss recovery are not in the viewport. A redo during an in-flight undo is kept and reloaded. |
| M9 Realistic tier | #284, #291, #296, #311 | realistic material specs and KTX2 sets; HDRI sky, TRAA and SSR on paving; model build keeps texture records | The Yard app's Light panel has a "Realistic look" toggle (SURF-look: `ctx.ground.renderer`, lazy) that swaps the **sky and environment only**; known gaps: meshes rebuilt after the switch come back stylized, the stylized post still runs over the realistic look, the KTX2 transcoder is unchecked in the Studio build, real-device look and timing stay `unknown`. The 50 texture and sky files are the real CC0 sets since #311 (19.7 MB; ambientCG and Poly Haven). Normal maps are shipped but not applied (triplanar needs a per-axis blend). |

## `unknown`, and why

| What | Why it is `unknown` |
| --- | --- |
| Every phone budget (first render, fps, p95 latency, memory, stamp-to-chip) | No phone has been run. The phone bake-off is on hold (ADR 0029, 2026-12-03 table). |
| Backend default (`auto` or WebGL 2) | The rule is "on any test phone". On an Apple M1 laptop with a real GPU, WebGPU was equal or faster up to 1 million blades; at 2 million one run was about 6 % lower, within run-to-run spread ([yard-bakeoff.md](verification/yard-bakeoff.md)); the phones decide. |
| WebGPU on a real adapter in Studio | The only WebGPU runs are the bake-off page on one laptop. Every Yard pixel test runs on headless WebGL 2 (software GL): headless Chromium here has no usable WebGPU. A real device loss was never reproduced. |
| Tier numbers (shadow map, grass caps, terrain cells) | Provisional until phones are measured. The start-up micro-benchmark is not wired, so `high` never appears. |
| Gate 2: fitted-scan residuals on the owner's lot (M8-01) | There is no scan of the owner's lot in the repository. Synthetic recovery passes (1 mm, 0.01°). That is consistency on exact data, not field accuracy. |
| Splat alignment accuracy, reality-view frame time and memory (M8-02) | No real splat or survey, nothing measured on hardware. |
| Live fal call: price, payload and quality (M7) | Never called. The endpoint id, payload fields, 50,000 microdollar price and 500,000 microdollar budget come from the plan. |
| Photo-matching error on the owner's photos (ADR 0026 gate, 10 px) | No owner photos. Only synthetic cameras were tested. |
| Real-map look, seams, GPU memory, decode time and frame time of the realistic tier | The real sets passed headless WebGL 2 loader tests only; nobody has looked at them in a browser or measured a device (yard-m9.md). |
| Asset downloads for M4 | Approved 2026-12-03 but not done. No prop or plant is downloaded. The manifest holds the #334 font records and the 50 M9 texture and sky records (real since #311). |
| KTX-Software tools | ADR 0029 records `ktx` and `toktx` as not yet approved. M9-04 ran `ktx` v4.4.2 from a scratch folder to build the real KTX2 files (`scripts/assets/convert.py`; not installed, not a dependency). The owner should confirm that and update the ADR. `toktx` (models, M4-06) has not been run. |

## Still to build

From the milestone reports. Items may have moved since; check the open issues.

1. **The app viewport.** Terrain, cameras, sun, post, options, starters, save status and the journey tests are in. Still missing: CSS2D labels and context-loss recovery. A redo during an in-flight undo used to report `saved` and drop the redone option on reload; Sync now keeps it.
2. **Shape follow-ups:** tools for retaining wall, steps, path and mound; edge picking and corner editing in the 3D view; the kernel `grade` op (move the preview off the main thread); plants and paint accepted by `write_options` with a `not_checked` line; "turn this drawn terrace into a stamp".
3. **TypeScript builders** for fence, pergola, fire pit and the other M4 kinds; the ez-tree bake; confirm or remove for existing trees.
4. **Terrain:** the HRDEM context skirt (M2-01b); moving the packaged viewer and golden renderer to the Yard renderer (D9, M2-09b).
5. **Assets:** the `yard-assets/` GET route in `studio/server.py`; prop and plant downloads once the owner confirms them; a Basis transcoder budget line if KTX2 ships in the Studio build.
6. **Engine values:** wall face area and steps in `checks.json`; a sun map, slope classes and back door for starters.
7. **Known limits:** op-log compaction; one paint raster per draft, not per option; wind and idle events not wired to the loop. Realistic look: rebuilt meshes come back stylized, the stylized post still runs over it, normal maps are not applied.

## Run it

Everything below was checked against `main`. The viewer must be built before Studio or a pack can use it.

```bash
npm ci --prefix viewer && npm run build --prefix viewer
```

Studio (the contractor Studio with the Yard parts in its 3D view). Opens `127.0.0.1:8765` (`slopepack serve` also defaults to 8765: give one a `--port` to run both); see [STUDIO_SETUP.md](STUDIO_SETUP.md):

```bash
uv run slopepack studio
```

URL switches on the Studio page:

| Switch | Effect |
| --- | --- |
| `?renderer=webgl` | Forces the WebGL 2 backend. Any other value, or none, is `auto`: WebGPU if the browser has an adapter, else WebGL 2. `?renderer=webgpu` is therefore the same as `auto` in Studio. |
| `?debug=perf` | Shows `tier · dpr · backend`. A development build also loads stats-gl and the Inspector. See [PERFORMANCE_RUNBOOK.md](PERFORMANCE_RUNBOOK.md). |
| `?ui=yard` | Mounts the Yard app in place of the Studio screens (APP-01, #309). |

The packaged viewer on a phone, read-only, over the local network (prints a link with a token; the pack must be built first):

```bash
uv run slopepack serve --lan --lot lots/<lot>
```

The bake-off page. Build it, then run it on a laptop, or serve it to a phone (WebGPU on a phone needs https or `adb reverse`; the full procedure and results table are in [yard-bakeoff.md](verification/yard-bakeoff.md)):

```bash
npm run build:bakeoff --prefix viewer
uv run python scripts/measure_perf.py --page bakeoff --renderer webgpu --headed --out work/bakeoff/laptop-webgpu.json
uv run python scripts/measure_perf.py --page bakeoff --renderer webgl --headed --out work/bakeoff/laptop-webgl.json
```

Add `--grass yard` for the real grass. The reality page builds with `npm run build:reality --prefix viewer`; the other test pages with `build:yardtest`, `build:hatchtest` and `build:losstest`.

Assets and generated code:

```bash
uv run python scripts/assets/placeholders.py     # flat-colour stand-in textures for tests (the committed files are the real sets)
python scripts/assets/convert.py <zip_dir>       # rebuild the real KTX2 sets from the downloaded ambientCG/Poly Haven files; needs Pillow and `ktx`
node viewer/scripts/assets/build.mjs [--src assets/src] [--out assets] [--size 1024] [--no-optimize]   # models to GLB; needs gltf-transform and toktx (not yet approved); --no-optimize needs --out
npm run gen:ops --prefix viewer                  # TypeScript from schema/design_ops.schema.json (--check in CI)
npm run gen:thumbs --prefix viewer               # catalogue thumbnails (--check in CI)
```

Tests. This is the core of what CI runs (`.github/workflows/ci.yml`); CI also installs the `scan` extra, fetches WhiteboxTools and the vertical grids (`uv run python -m slopepack.wbt fetch`, `uv run python -m slopepack.grids fetch`), checks `gen:ops` and `gen:thumbs`, builds `build:spatial` and installs Chromium for Playwright. The strict variable makes a skipped test fail (except `optional_tool`) and aborts if WhiteboxTools or the grids are missing; the full run takes 45 minutes or more.

```bash
cd viewer && npm ci && npm run typecheck && npm test && npm run build
uv run ruff check . && uv run ruff format --check .
SLOPEPACK_STRICT_TESTS=1 uv run pytest -rs
```

Bundle sizes against the budgets (initial set 308,000 B gzip, lazy chunks 200,000 B, manifold WASM 230,000 B):

```bash
uv run pytest tests/viewer/test_bundle_budget.py -s
```

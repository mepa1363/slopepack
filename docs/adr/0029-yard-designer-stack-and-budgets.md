# 0029. Yard Designer: stack, budgets and scope

Status: accepted (2026-12-01). The owner gave the direction "start with something
straightforward and don't limit ourselves early", then delegated the remaining choices
("use your best judgment to make the decisions for me"). Those choices and their reasons are
under [Decisions made on the owner's behalf](#decisions-made-on-the-owners-behalf).

## Context

The homeowner track (ADR 0021) needs a game-like 3D designer for sloped yards that stays
smooth on phones. ADRs 0021 and 0023 limited it to code-drawn, instanced visuals with no
GLTF, under a 540 kB three.js chunk ceiling, and froze image providers. A late-2026 review
of the three.js ecosystem (research report, 2026-12-01) found three things:

- three.js r187 ships `WebGPURenderer`, which falls back to WebGL 2 automatically.
- TSL is now the shader path.
- On phones, memory and download size bind before GPU features do.

The full design is in [YARD_DESIGNER_SPEC.md](../YARD_DESIGNER_SPEC.md).

## Decisions

1. **Framework.** Keep vanilla three.js and Solid 2 for the HUD. Do not adopt R3F,
   Threlte or `solid-three`. The design document, scene compiler and kernel are
   framework-free TypeScript.
2. **Renderer.** Upgrade three r170 → r187 in steps of no more than ten releases. Use
   `three/webgpu` (`WebGPURenderer` with automatic WebGL 2 fallback) and write all new
   shaders in TSL. **Gate:** the M0 bake-off. If WebGPU is more than 10 % worse than
   `WebGLRenderer` on frame time or memory on any test phone, the default backend becomes
   `WebGLRenderer`, and this ADR records the numbers.
3. **Bundle budget.** Retire the 540 kB three-chunk ceiling and the strict-xfail in
   `tests/viewer/test_bundle_size.py`. Replace them with gzip budgets: an initial budget
   (provisional ≤ 300 kB on the entry set; D8 widened the set to the first 3D frame and locked it at 308,000 B = 279,756 B + 10 %) and per-lazy-chunk budgets
   (≤ 200 kB). A budget is raised only by editing this ADR.
   M0-02 (three r187, 591,287 B raw) raised the old ceiling to 592,000 B for one step; M0-03
   deleted it. At M0-03 the initial set was the Studio entry plus its static imports (Vite manifest) (history; D8 changed it). It
   measured 184 kB gzip at M0-03 (entry 39.7 kB, three 144.5 kB), so the 300 kB provisional
   budget has wide headroom until M0-05 locks it at measured + 10 %. Both budgets are in
   `viewer/bundle-budget.json`, checked by `tests/viewer/test_bundle_budget.py` (run with `-s` to
   print the measured sizes). Changing one touches this ADR, the JSON and
   `test_budget_file_follows_adr_0029`. Lazy budgets cover JS chunks. The manifold WASM has its own
   budget, `wasm_gzip_bytes` in the same file: 230,000 B gzip, measured 208,680 B (542.7 kB raw) at
   M3-06 plus 10 %. It is fetched only after the first wall commit and is never in the first-frame set.
4. **Assets.** Lift "no GLTF / no downloaded assets" (ADR 0021, ADR 0023) for **CC0**
   assets only, through the `gltf-transform` Meshopt + KTX2 pipeline with a licence and
   hash manifest. Structures (deck, wall, steps, fence, pergola, path, terrace) stay
   procedural, because they must be dimensionally true.
5. **Pre-approved dependencies.** These are the ones listed in spec §10. Others need a line here.
6. **Numbers.** The browser may compute *preview* values (cut/fill, slope, wall height)
   for feedback. They are labelled as previews, replaced by engine values, and bounded by
   CI parity tests. The engine stays the only authoritative source (ADR 0021).
7. **Draft v3.** Draft v2 (ADR 0023, built in P2) already holds `objects`. v3 adds `stamps`,
   `plants`, `paint`, an op log and option branches. The v2 → v3 migration and the refusal
   rules follow the ADR 0023 pattern: v1 and v2 open as v3, and older code refuses v3 loudly.
   P2 `planting` objects stay objects (planting beds); `plants` starts empty (decision D2).
8. **Build on P1–P4, don't restart.** The homeowner P1–P4 work (massing, objects, drawing,
   options, chat, option summary) is the baseline. Yard Designer ports and extends it; see
   the baseline table in [YARD_DESIGNER_PLAN.md](../YARD_DESIGNER_PLAN.md#baseline-what-already-exists).
9. **UI.** The look, components and interactions are specified in
   [YARD_DESIGNER_UI.md](../YARD_DESIGNER_UI.md). The mockups in `docs/design/yard-designer/` are
   the visual reference. Fonts (Young Serif, Atkinson Hyperlegible; both SIL OFL) are
   self-hosted as woff2 assets with their licences, so Studio makes no font network calls.

### M0-04 renderer wiring (recorded measurements)

Studio's 3D scene now renders through `yard/render/adapter.ts` (`WebGPURenderer`, WebGL 2
fallback, `?renderer=webgl` to force it). `three.webgpu.js` and `three.tsl.js` sit in a lazy
`three-webgpu` chunk (166.6 kB gzip, under the 200 kB lazy budget); `three.core.js` and
`three.module.js` stay in the initial set, which measured 101.4 kB gzip. Everything the first 3D
frame needs (initial set + `scene3d` + `three-webgpu`) is about 278 kB gzip. M0-05 decides which
of these two figures the 300 kB budget locks. Only Studio's scene moved: the packaged viewer and
the golden renderer (`spatial-renderer.ts`) stay on `WebGLRenderer` and GLSL for now, because they
depend on `readPixels`, local clip planes and `ShaderMaterial`.

## Answers to the open questions (straightforward defaults)

| Question | Decision |
| --- | --- |
| Primary device | Design on a laptop first (Studio). Build the renderer, gestures and budgets for phones from day one. Phones view and lightly edit via the packaged viewer and `serve --lan` (read-only at first). |
| Grading style | Parametric stamps are the main tool. A `concept` brush (raise, lower, smooth) is also available, labelled `concept`, and excluded from checks. |
| Block or warn | **Warn, don't block.** Tint plus a chip for pass, warning, fail or unknown. Block only invalid geometry: self-intersection, outside the data extent, or under 3 raycast hits (ADR 0024). |
| AI photoreal | A **reward moment** ("Make it real" button), not part of the core loop. Budget-gated, watermarked, and it never feeds numbers. |
| Splats | **Backdrop only** ("reality view"), never editable, never overriding measured terrain. M8. |
| LLM provider | Already decided 2026-11-30 (HOMEOWNER_PLAN decision 1): Anthropic Sonnet through the `anthropic` SDK, key from `ANTHROPIC_API_KEY`. This ADR changes nothing about it. ADR 0025 rules are unchanged. |
| Desktop only (MVP) | Still true for *editing* in the first release. Phone viewing is in scope. |

## Decisions made on the owner's behalf

The owner delegated these on 2026-12-01. Each one favours accuracy first (CLAUDE.md
priority 1) and the smallest change to built work.

| # | Decision | Why |
| --- | --- | --- |
| D1 | **Accept this ADR as written.** The WebGPU default stays gated by the M0 bake-off (decision 2). | The gate already guards the one risky choice. Everything else is reversible per milestone. |
| D2 | **P2 `planting` objects stay `objects` (kind `planting`, shown as "Planting bed").** v3 `plants` holds individual plants with a species and starts empty on migration. A plant may name the bed it sits in (`bed_id`, optional). | This reverses the earlier proposal to migrate plantings into `plants` with `species: null`. A P2 planting is a bed: a polygon with a soil depth, whose soil ADR 0028 counts in "soil to add". Turning beds into point plants would lose the footprint and the soil, and change built option summaries. Beds and plants are different things to a homeowner too. |
| D3 | **Heights render at true scale by default.** "Make slopes easier to see" (1×, 1.5×, 2×) is an optional, render-only view setting with a visible "heights × N" tag (UI guide §3.4). | Accuracy first: a default exaggeration would make every slope look steeper than it is, in the place homeowners judge their yard. The mockups' 1.5× was for legibility on a small SVG. |
| D4 | **The hand-edit op log is `design_ops`.** P4 chat replies (`editops.py`) stay exactly as ADR 0025 defines them and compile into design ops. | No churn to the built and tested chat path. One op log for undo, branches and history. |

### M0 gate decisions (owner delegated: "take the lead", 2026-12-02)

D5 to D9 were **approved by the owner 2026-12-03**.

| # | Decision | Why |
| --- | --- | --- |
| D5 | *(approved by the owner 2026-12-03)* **The decision-2 comparator is WebGPURenderer on its WebGL 2 backend**, not the classic `WebGLRenderer`. If WebGPU is more than 10 % worse on frame time on any test phone, the default becomes `forceWebGL` on the same renderer. | Spec §8.1 writes every new shader in TSL. Classic `WebGLRenderer` cannot run TSL node materials, so it cannot be the fallback without a second shader path for everything. The WebGL 2 backend is also exactly what a phone without WebGPU gets. |
| D6 | *(approved by the owner 2026-12-03)* **The bake-off terrain stays a synthetic slope.** The owner's lot terrain arrives with M2-01. | The bake-off measures rendering cost at 512 x 512 cells; the cost does not depend on the lot's shape. The scene is identical on every device, which a per-lot terrain would not be. |
| D7 | *(approved by the owner 2026-12-03)* **GPU memory is an estimate** (buffer sizes, shadow map, render targets), plus the JS heap where the browser offers it. Frame time decides the 10 % rule. | A page cannot read device GPU memory. The estimate is the same on both backends by construction, so it cannot separate them; it is there to catch growth, not to pick a backend. |
| D8 | *(approved by the owner 2026-12-03)* **The initial budget is locked at 308,000 B gzip** (measured 279,756 B + 10 %), on the **first-3D-frame set**: the Studio entry, its static imports, and the 3D scene's chunk with its static imports. The lazy budget stays 200,000 B per chunk. | Spec §9.1 budgets what is downloaded before the first terrain frame, not just the entry. Counting only the entry (101 kB) would hide the 167 kB renderer chunk the first frame needs. |
| D9 | *(approved by the owner 2026-12-03)* **Only Studio's scene moves renderer in M0.** The packaged viewer and the golden renderer stay on `WebGLRenderer` until M2-09. | They rely on `readPixels`, local clip planes and `ShaderMaterial`. Moving the packaged viewer is its own task, because phones get it. |

Backend default: **not decided.** On an Apple M1 laptop (headed, real GPU) WebGPU was not worse
than the WebGL 2 backend at any load tried (see `docs/verification/yard-bakeoff.md`), so there is
no evidence against `auto` so far. The rule is "on any test phone", so the phone runs still decide.

### M1 decisions (owner delegated: start M1, 2026-12-02)

| # | Decision | Why |
| --- | --- | --- |
| D10 | **Options stay tags on items** (the existing `option` field and `Draft.options: dict[Slot, Label]`), not separate branches. There is one linear op log with global undo. `set_option` ops (`create`, `rename`, `copy`, `delete`) edit the slots, and the client function `optionView(doc, slot)` is the "branch". Spec §4.1 and §4.4 are edited to match (no per-option op cursors). | P2 and P4 already store `option` on every feature and object, and ADR 0028's summary reads it. Separate branches would need a second history model and a migration of built work for no user-visible gain. |
| D11 | `POST /projects/<id>/design/ops` **does not run checks** (they take seconds). It returns `checks` with status `stale` and `engine_values: {}`. The Recalculate job stays. The body may carry `base_cursor` for undo and redo: the log is truncated to it, then the ops are appended. | A 300 ms autosave cannot wait for the engine. Checks stay the engine's job and are never guessed. |
| D12 | The project-wide `revision` is reused. A stale write returns 409 `{code: "stale_revision", current: <n>}` (`StudioError` gains `extra`). A `busy` 409 (the lot writer is contended) is a different code and is retried without a rebase. | One revision counter means one rule for every writer (ADR 0017). |
| D13 | **No new runtime validator dependency.** A hand-written JSON Schema subset validator in TypeScript (`viewer/src/yard/doc/validate.ts`) checks ops. A test fails when the schema uses a keyword outside the supported subset. `json-schema-to-typescript` 16.0.0 and `datamodel-code-generator` 0.107.0 are pinned exactly as dev dependencies. | Keeps the initial bundle small and the validator auditable. Pydantic validates in Python. |
| D14 | Every id is 32 hex (`^[a-f0-9]{32}$`), minted by the client. Ops carry `op_id` (dedupe), `origin` (`hand`, `chat`, `template`, `migration`), `at` (`YYYY-MM-DD`, so apply is deterministic) and `note` (becomes `provenance.method`). The union is named `DesignOp`; `EditOp` stays the chat union in `editops.py`. | Same id shape as features and objects. A deterministic apply is what makes the Python and TypeScript parity test possible. |
| D15 | Draft v3 has a top-level `tombstones: [Identifier]`. A removed id is listed there and is never reused. The M1-07 parity check against the P4 results excludes `tombstones`. | Spec §4.3 requires removal to leave a tombstone. P4 removed objects without one. |

Schema notes (M1-01): the schema is `schema/design_ops.schema.json`. Every object has
`additionalProperties: false`, except the two maps `Values` (parameter name to `Value`) and
`id_map` (copied id to new id). The `paint` op names its class `paint_class`, because `class` is a
reserved word in the generated code. Date patterns use `[0-9]`, because `\d` matches more digits in
Python than in JavaScript.

Apply notes (M1-03): `design_ops.apply` and `applyOp` refuse the same ops with the same codes. The
Python side also runs `Draft.model_validate` on the result as a backstop, which adds the list caps
(for example 100 objects, 2000 plants) and the footprint-versus-size check. To keep the TypeScript
preview from accepting what the server refuses, both sides enforce the coordinate bounds, the
`level_m` range, "a bed and its plants stay in one option", and "a new size needs the new
footprint in the same op" (`length_m`, `width_m` and `diameter_m` change only together with
`geometry_projected`). The chat grounding check in `validate` only requires that `text` is present
(and refuses `src: "user"` from chat). The full ADR 0025 rule (the number appears in the user's
words) stays in `editops.py`/`grounding.py`, and the M1-07 compile step is where it is enforced.
`engine` and `text` sources are stored as `user-set` params. A paint stroke was refused
`not_implemented` until M5-03 (see below).

### M2 decisions (owner delegated: start M2, 2026-12-02)

| # | Decision | Why |
| --- | --- | --- |
| D16 | **Accepted** (owner, via the delegating session, 2026-12-02; see the M2-13 notes below, which measure the first-frame set at about 283 kB and wire `camera-controls` in M2-13). Originally proposed in M2-01; reverting means moving one dynamic import: `three-mesh-bvh` and `camera-controls` load as lazy chunks (natural code-splitting from a dynamic import; a manual `yard-interact` group was tried and pulled three's core into a statically imported chunk, so it was removed) right after the first terrain frame, not in the initial set as spec §10 says. `suncalc` (about 3 kB) stays initial. | The first-frame set is 280,153 B of the 308,000 B budget (D8), so 27.8 kB is left. `three-mesh-bvh` measured 15.0 kB gzip tree-shaken in its own chunk (M2-01; the 64 kB figure is the untreeshaken file) and `camera-controls` is about 12 kB, so both would fit, but only about 1 kB of headroom would remain for M2-05 to M2-11. Picking waits about one frame (M2-01 builds the mirror after the first frame); cameras follow the same rule in M2-04. The alternative is loading them initially, which fits today but leaves little headroom. M2-01 imports `three-mesh-bvh` (lazy); `camera-controls` arrives in M2-04. |

### M8 decisions (owner delegated: start all remaining milestones, 2026-12-02)

Numbering note: the M8 decision below and the first decision of the M7 table (further down) were
both written as D17. They are different decisions. Cite them with the milestone: **M8 D17** (Spark)
and **M7 D17** (browser-rendered passes). M7 D18 to D20 follow the M7 D17 line.

| # | Decision | Why |
| --- | --- | --- |
| D17 | **Accepted by the owner for M8-02 (install requested 2026-12-03).** Spark 2.4.0 (npm, MIT licence, peer `three >=0.180.0`, no runtime dependencies, WebGL 2 only) is allowed for the M8-02 reality view only. Registry facts: unpacked 17,189,886 B; the minified module `dist/spark.module.min.js` is 2,852,378 B raw and **981,097 B gzip** (measured on a scratch install outside the repo). That is five times the 200,000 B lazy budget, so the reality view is built as its own page (`viewer/reality.html`, `vite.reality.config.ts`, `reality-dist`), like the bake-off page: it is never in Studio's initial set, never in a Studio lazy chunk, and nothing under `viewer/src` outside `yard/reality/` imports it (`tests/viewer/test_yard_reality.py`). First real build (measured): page chunk 136,100 B gzip, `spark-backend` chunk 954,780 B gzip (whole module, nothing tree-shaken away). Its own budget, enforced by `tests/viewer/test_yard_reality.py`, is measured + 10 %: page 150,000 B, Spark chunk 1,050,000 B. Studio's 308,000 B and 200,000 B are unchanged. Spark's shaders are not TSL; that is the one place the TSL rule (spec §8.1) is waived, limited to the WebGL-only reality view. | Spec §10 lists Spark as excluded until M8. The plan asks for ExtSplats (float32 centres) in a separate WebGL-only view. Float16 centres quantise at about 6 cm 100 m from the splat origin, which is why ExtSplats are used. The size differs from the spec's lazy-chunk assumption: this is recorded here, and the owner accepted a page of about 1 MB gzip for an optional backdrop. |

## Owner approvals of 2026-12-03

| Item | Status |
| --- | --- |
| D5 to D9 (M0 gate decisions) | Approved. |
| Fonts: Young Serif and Atkinson Hyperlegible (SIL OFL), self-hosted as woff2 | Approved and downloaded (M2-17): `assets/fonts/`, see the M2-17 notes. `tokens.css` keeps Georgia and `system-ui` as the fallback. |
| Spark 2 (`@sparkjsdev/spark` 2.4.0) for the M8-02 reality view | Approved (M8 D17). Installed in `viewer/package.json`; built as its own page, never in Studio's chunks. |
| Asset downloads for M4 (props, plants) and M9 (realistic textures, HDRI sky) | Approved. M9 done in #311 (48 textures and 2 sky files, CC0, 19.7 MB, fetched 2026-12-03). M4 not done: no prop or plant is downloaded. |
| Phone bake-off | **On hold.** The backend default of decision 2 stays undecided until phones are measured. |
| KTX-Software `ktx` CLI (M9-01) and `toktx` (M4-06 `build.mjs`), build-time tools for KTX2 | **Not yet approved as tools.** M9-04 ran `ktx` v4.4.2 from a scratch folder (not installed, not a dependency) to build the real texture and sky files, so the owner is asked to confirm that use; `toktx` has not been run. |

## Unfreezing schedule (ADR 0021 boundary)

| Module | Unfreezes in | Why |
| --- | --- | --- |
| `image_providers`, `fal_images` | M7 | Make it real |
| `render_controls` (passes) | M7 | Depth/ID conditioning |
| `image_experiments` | M7 | Deviation, not in the original schedule: both adapters import it (`Budget`, `Consent`, `ImageRequest`) and it imports `render_controls`, so Studio cannot import the adapters while it is frozen. Copying the tested budget and consent code was rejected. Unfrozen in M7-01 (issue 241). |
| `object_identity` | Stays frozen | Not needed: the yard IDs follow ADR 0015 |
| `scan-workspace` | Stays frozen | Free scale is still disallowed |

Each unfreeze edits `tests/test_frozen_boundary.py` in the same PR and cites this ADR.

## Supersedes

- ADR 0021: the bullet "objects drawn in code … no GLTF" applies to structures only.
- ADR 0023: "the three.js chunk is near its ceiling … no GLTF assets" in Context.
- `docs/HOMEOWNER_PLAN.md` open decision 3 (headroom).
- The CLAUDE.md stack list is updated with the §10 dependencies in M0.

## Consequences

- The viewer is restructured into `viewer/src/yard/*`. The existing `studio/scene3d.ts`,
  `massing.ts`, `objects3d.ts`, `drawing.ts`, `selection.ts`, `chat-panel.ts` and
  `option-cards.ts` are ported (not duplicated), then removed.
- Two implementations of op application and grading exist (TS preview, Python
  authority). Shared fixtures under `tests/fixtures/yard/` keep them in step.
- A new failure mode: WebGPU-specific bugs. `?renderer=webgl` and the CI WebGL run
  mitigate it.

## Device loss recovery (follow-up, three r187)

Verified in `three@0.187.0` source (`WebGPUBackend.js`, `Renderer.js`), not on a real lost GPU:

- `webglcontextrestored` never fires for WebGPU, so the WebGL-only recovery in `scene3d.ts` left
  a lost WebGPU device frozen behind the banner.
- `WebGPURenderer` never clears `_isDeviceLost` after a loss, so the renderer cannot be reused;
  the adapter is rebuilt on the same canvas (`viewer/src/studio/recovery.ts`: one attempt at a
  time, 3 tries with a growing wait, a visible message after the last failure, no retry after).
- three deliberately ignores `device.lost` with `reason: "destroyed"`. That is how the adapter
  releases its own device, and it means `device.destroy()` cannot simulate a loss: tests inject
  it through `renderer.onDeviceLost` instead.
- Not shown: a real driver or GPU reset. Headless Chromium here exposes a WebGPU adapter but its
  first canvas frame fails validation, so the Playwright WebGPU test skips with that reason.

## Tests that would catch a wrong assumption

- `viewer/tests/yard/recovery.test.ts` (via `tests/viewer/test_yard_render.py`): the recovery
  logic with a fake adapter factory; `tests/viewer/test_webgpu_loss.py` on a usable WebGPU only.
- `tests/viewer/test_bundle_budget.py`: gzip sizes per chunk against the table above.
- `tests/yard/test_parity.py` and `viewer/tests/yard/parity.test.ts` both run every
  fixture in `tests/fixtures/yard/` and compare within the spec §6.4 tolerances.
- `tests/test_sun.py`: Calgary at solar noon on 2026-06-21 has an altitude within 0.1° of
  the NOAA reference and an azimuth of 180° ± 0.5°. The TS conversion test asserts the ENU
  direction has a negative north component and a positive up component.
- `tests/yard/test_assets_manifest.py`: every shipped asset has a CC0 licence, its sha256 and
  bytes match, and its textures are KTX2 within the size limit.

### M1-07 notes: chat compiles to design ops

- `chat.compile_resolved` turns the resolved chat operations of one message into one `batch` with
  origin `chat`; `design_ops.apply` makes the draft. `editops.py`, `grounding.py` and `resolve()` are
  unchanged. The checked publish path (`edit_objects`) still writes the draft, undo stack and
  checks; the batch is then appended to the log (`design.append_chat_batch`) only when
  base + log + batch reproduces the stored draft exactly. Otherwise the log restarts (ADR 0030).
- A size the user wrote is `src: "text"` with the user's words in `text`; an engine fact is
  `src: "engine"`; a default stays `default`. Chat never emits `src: "user"`.
- Two schema/apply changes were needed so the P4 method text survives: `Note` allows 400 characters
  (was 200), and an `update` that carries a `note` sets `provenance.method` and `acquired` (Python
  and TypeScript, one new parity step).
- Known difference from P4: an op carries no ground sigma, so an added object's
  `provenance.sigma_v_m` is null, and an `update` that changes `geometry_projected` sets it to null
  (P4 re-sampled it; keeping the old value would be false precision on a new place). The checks sample the ground themselves. The parity test
  (`tests/studio/test_chat_p4_goldens.py`) sets sigma and `tombstones` aside; everything else, and
  every reply sentence, is identical to the P4 goldens.

**M2-07 notes (labels, TruthChip).** `chip-model.ts` holds every string (tested); `TruthChip.tsx` draws it (mounted and clicked in headless Chromium); `render/labels.ts` is the CSS2D layer, untested and not wired into Studio; styles come with tokens.css (M2-10). A known value cannot carry status `unknown`; one effective status feeds badge and popover. Open: UI guide §6.1 says chip heights use 1 decimal but the M2-12 formatter gives `2.40 ± 0.15 m` (spec §11: ± sigma) — owner to settle; the popover lacks date and sigma rows (needs a date field in the quantity); the "checking…/checked" state line is M2-10; `statusBadge` throws on a bad engine status, so wiring needs an error boundary. CSS2DRenderer lands in the shared `three` chunk (about 1 kB gzip).

**M2-10 notes (HUD shell).** Built: `tokens.css` (all UI §2.1/§2.4 tokens; a test pins the hex values to the guide and checks 14 text/background pairs at WCAG ≥ 4.5), `Shell.tsx` (AppHeader with the option tabs written inline, VerbRail with the six verbs; there is no separate OptionRibbons component yet) and a Playwright layout test (390×844: verb grid in the bottom 160 px as 2×3, no horizontal overflow; 1280×800: 76 px rail; 44 px targets). **Not built:** the phone A/B/C pill row (options just wrap), keys 1–6 (so no `aria-keyshortcuts`), the mockups' icon paths and the stepped-slope glyph in the wordmark, the self-hosted Young Serif and Atkinson Hyperlegible woff2 files and the `assets/manifest.json` entries — downloading needs the owner's explicit OK (sources: fontsource on jsDelivr, OFL.txt from google/fonts), so `tokens.css` falls back to Georgia and `system-ui` as UI §2.3 allows. Also not built: the tablet bottom sheet, option context menu, keys 1–6, undo/redo state, the wiring to `yard/doc` and the runtime "rendered text must be a copy string" check (the static scan in `test_hud_copy.py` covers views); no screenshots yet (the shell is not mounted in Studio).

### M5-03 notes: the paint raster (spec deviation, owner to confirm)

- Spec §4.1 and §6.5 describe `paint` as a reference to a PNG with a sidecar. Apply must be a pure
  function of the document and the op, in both languages, so the document now carries the raster:
  `paint = {raster_sha256, classes, cell_m: 0.1, runs}`. `runs` are sorted, merged
  `[row j, first column i, length, class index]` rows of a sparse lattice; `raster_sha256` is the
  SHA-256 of `canonical_json(runs)`; `classes` lists the classes that still have cells, in the fixed
  order `lawn, mulch, gravel, pavers, flagstone, soil`. A PNG is an export of the runs, not the truth.
- The lattice is global: cell (i, j) covers [i h, (i+1) h) in EPSG:2955 metres, h = 0.10 m, centre
  ((i + 0.5) h, (j + 0.5) h). Assumption to check against the terrain grid: it lines up with a
  terrain whose origin is a multiple of 0.10 m. The 1.0 m disk test counts cells in integers
  ((2i+1)² + (2j+1)² ≤ 400, 316 cells, no ties because the sum is 2 mod 8).
- A stroke marks cells whose centre is within `radius_m` of its polyline; later strokes overwrite;
  there is no eraser yet. A stroke that marks no cell leaves `paint` null. Python and TypeScript use
  the same operation order (no hypot, no fused multiply-add); `paint.json` holds the bytes.
- Limits (a refusal, code `invalid`, in both languages): at most 1,000,000 cell centres tested per
  stroke, at most 200,000 runs, stroke points in 0 to 10,000,000 m. A chat-origin `paint` op is refused
  (`ungrounded_number`) until a grounding rule for strokes exists.
- Provenance: the paint layer has no provenance record of its own yet. It is a `designed` layer by
  construction (every cell comes from a user stroke, none from measurement) and never edits the
  measured ground; a provenance record per stroke is an open decision.
- Open for the owner: `paint` is one raster for the whole draft, not per option (spec §4.1 has one
  `paint`; options are tags on items, D10). Painting in option B shows in A, and copying an option
  does not copy paint. A per-option layer needs `option` on the `paint` op and a schema change.
  Stroke points are range-checked to 0..1e7 only, not to the lot (the plan's test paints at the origin).

### M2-01 notes

- The terrain grid is capped per tier and every vertex is a real source cell. When it is decimated (low tier: 128 per side), a quad is drawn only if every source cell in its span has data. The inferred wash-out is decided per sampled cell, so a one- or two-cell inferred strip can show as measured on a decimated tier (open; only the low tier is affected for lots under 25 m).
- Markers and draped lines are placed with the full-resolution heights (plus 0.12 to 0.2 m); on a decimated tier of a rough lot they can sink under the drawn grid. Numbers are unaffected: they come from the full-resolution Terrain, never from the mesh or the mirror.
- `setHeights` updates the height texture only. M3 must also refresh normals, bounds and the no-data index.
- Deferred: the HRDEM context skirt (a data-pipeline change: `steps/dem.py`, `package.py`, `packschema.py`; owner question on whether it shows in Orbit) and a WebGPU pixel check (headless has no usable WebGPU).

**M2-11 notes (storybook renderer — partial).** Built: `scene/section.ts` (dig/fill regions between the ground profile and a pad level, exact polygon areas, seeded ink-wobble offsets, render-only height exaggeration 1×/1.5×/2×), Node tests with exact answers (pad at the mean height: dig and fill equal within 1 %, 0.9 m² each), and a headless ID-pass test (flat dig and fill colours: pixel counts within 1 %; two still renders byte-identical). `exaggerate()` is a pure function; applying it to the scene and the plan's scene-level check (raycast at (3, 7) stays 1.400 at 1.5×) are still open. **Not built, and the plan's M2-11 is not done:** the banded-shading material pass for the full scene, the ink outline pass with the wobble applied to lines, the diorama section *meshes* (side walls, topsoil band) and the hatch textures on dig/fill (the test uses flat IDs, not hatches), applying the exaggeration to the scene (no node wiring), the WebGPU backend (unrun) and any Studio wiring. The byte-identical test covers a flat fixture, not shading or outlines.

**M2-06 notes (post).** `render/post.ts` builds a `RenderPipeline`: scene pass with GTAO (AO target at half resolution; the depth/normal pre-pass is full resolution, so medium/high do three scene renders per frame — pre, scene, mask — and low does two plus the composite; halving the pre-pass is untried), a selection mask pass (objects on layer 1 via `PassNode.setLayers`, flat white, `samples: 0`, ignoring background, fog and clear colour), a disc dilation of exactly 2 px minus the object, composited in `--ink`, and SMAA imported lazily via `enableSmaa()`. The `low` tier keeps only the outline. Test (WebGL 2, headless, DPR 1, antialias off, light clear colour, camera moved after creation): the GPU ring equals a Python dilation of the GPU mask pixel for pixel on both tiers, and no gold pixel lies outside the mask. `render/dilate.ts` is a Node-tested reference of the same kernel, not shared with the pixel test. **Deviations and unknowns:** the mask is the selected object's whole silhouette, not depth-tested, so a hidden part of a selected object still gets a ring (no occluder fixture); the width is 2 device px (UI §3 states CSS px and a 2.5 px gold outline outside an ink line: owner to decide); the override material drops `positionNode` and alpha, so displaced or alpha-tested objects (wind, foliage cards) need their own mask material; not wired into the Studio loop; the WebGPU backend is unrun; GTAO and SMAA pixel output is not asserted and SMAA is not exercised; the `three-post` chunk-group budget check is not added (nothing imports `post.ts`); the pixel-test uses a fixture, not Studio, so MSAA (the production default) is untested end to end.

### M2-05 notes (sun)

- Reference: `src/slopepack/sun.py` (NOAA algorithm, geometric altitude). `tests/test_sun.py`: solar noon on 2026-06-21 in Calgary is 13:38 MDT, altitude 62.40 deg within 0.1, azimuth 180 within 0.5; at 18:00 MDT the azimuth is in (225, 315); the ENU direction at noon has N < 0 and U > 0.
- **suncalc is less accurate than the spec's 0.1 deg outside the solstice.** Measured against the NOAA reference on the three study dates (06:00 to 21:00): within 0.1 deg at the solstice, up to **0.21 deg in altitude and 0.21 deg in azimuth** around the September equinox. `SUN_SIGMA_DEG = 0.25` is the stated sigma of the sun vector, and a test fails if it grows. At 5 deg altitude that moves a shadow's length by about 4 %. The reference is geometric: refraction lifts the real sun by about 0.16 deg at 5 deg and 0.5 deg at the horizon, so below 10 deg altitude the stated sigma does not hold and the time bar says "shadow lengths are less certain" (no refraction term yet; the light turns off below the geometric horizon). Alternative if that is too much: use the NOAA algorithm in TypeScript and drop suncalc (owner decision).
- Geodetic assumption (EPSG:2955 to latitude and longitude): the pack origin is inverted with a Krueger series for UTM zone 11N (GRS80, central meridian -117, k0 0.9996) in `viewer/src/yard/render/utm.ts`, checked against pyproj to 1e-8 deg (`tests/test_sun.py`, `viewer/tests/yard/utm.test.ts`). NAD83(CSRS) is treated as WGS84 (under a metre; irrelevant to a sun direction). A pack in any other CRS shows no sun and says so.
- The low tier's shadow map is 1024 (`TIERS.low`), below spec 8.4's 2048 for phones; M0-05 left the tier numbers provisional until phones are measured. Not changed here.
- Open: the shadow map re-renders every frame (no `autoUpdate = false` yet; unverified on both backends).
- Times are America/Edmonton wall clock (Intl), never the device zone. The three study dates are 21 June, 21 September and 21 December (UI guide 5.10), not "months" as the plan row says.
- Shadows: one directional light, one shadow map (tier size), frustum fitted to the parcel box. The terrain receives shadows and casts none: whether `positionNode` displacement reaches the shadow depth pass on both backends is not tested (the pixel test covers a box shadowing flat terrain on WebGL 2 only). Hills do not shadow the house yet.

**M2-05 note, Alberta clocks.** Alberta stopped changing clocks in 2026 (IANA tzdata 2026c: `America/Edmonton` permanently UTC-6). The time bar uses `Intl` with that zone, so it follows whatever tzdata the browser or Node ships: an older runtime shows December as UTC-7, a current one as UTC-6, a one-hour difference in the sun position. Tests check the round trip through the zone, not a fixed December offset. Owner decision: confirm the study dates and the "local time" wording now that winter local time is no longer solar-standard.

**M2-08 notes (measure).** `interact/measure.ts` is the maths only (full-resolution Terrain, bilinear, `unknown` with a reason, slope sigma, `basis: inferred` when an end rests on an interpolated cell). The Plan/Orbit pick-two-points tool and the on-canvas readout are not built; they need the M2-07 TruthChip and M2-04 wiring. Heights are relative to the pack origin; the UI adds `origin.h`. The exact-answer test was written together with the implementation, not shown failing first.

**M2-03 notes (massing port).** `studio/massing.ts` moved unchanged to `yard/scene/massing.ts` (imports updated only; `massing.test.ts`, `objects3d.test.ts`, `legacy.test.ts` pass). Two deviations from the plan, for the owner:
1. **Trees stay on `THREE.InstancedMesh`, not `InstancedMesh2`.** `@three.ez/instanced-mesh` 0.3.x `InstancedMesh2` extends `Mesh` with `instancesCount`; its `count` is the number rendered last frame (the total is `instancesCount`) and `instanceMatrix` is an empty internal stub (matrices live in `matricesTexture`, read with `getMatrixAt`), so `massing.test.ts` assertions on both cannot hold unchanged, yet the plan says the test passes with imports updated only. Swap later with the test updated, or keep as is; owner's call. Not spiked on a GPU backend.
2. **massing.ts still has 5 material construction sites**, which the M2-02 layering rule forbids in `yard/scene`. A ratchet in `tests/viewer/test_yard_layering.py` allows exactly those 5 and no more; moving them behind the registry needs the tests' colour/opacity assertions rewritten.
`yard/scene/massing.ts` imports `studio/structures-view.ts`; that module must move with it when `studio/` is removed (M4). `render/legacy.ts` stays: `objects3d.ts` and the node-material upgrade still depend on it until M4.

**M2-04 notes (cameras).** `interact/frames.ts` (tested maths) and `interact/rig.ts` (camera-controls rig, lazy) are built and driven in a real browser, but **not yet wired into Studio**, which still runs `OrbitControls` in `scene3d.ts`: swapping it needs the on-demand frame loop to call `rig.update()` and the owner's OK on D16 (spec §10 lists camera-controls as initial). Known gaps, not hidden: no virtual stick (Walk looks by dragging, moves by WASD only); orbit clamp is relative to a flat plane through the target, so on a steep slope the camera can dip under uphill ground (clamp to `groundAt(camera)` is the follow-up); Plan has no animated transition (instant ortho cut); `smoothTime` is fixed; `resize` in Plan resets pan/zoom. Walk eye height reads the design ground from `groundAt`; off-terrain it falls back to y = 1.6.

**M2-05 note, suncalc 2.1.4.** `suncalc` is pinned to 2.1.4 (same package as spec §10; BSD-2), up from 1.9.0, whose upstream validation against JPL Horizons gives about 0.43 degrees typical sun error (we saw 0.21 degrees in altitude against NOAA near the September equinox). 2.x is about 0.08 degrees, ships its own types (the local `declare module` shim is gone), works in degrees with azimuth clockwise from north, and returns the apparent (refracted) altitude. `src/slopepack/sun.py` now offers `apparent_altitude` (NOAA's refraction formula) and the fixture stores both altitudes; the TS side compares apparent to apparent. Measured, sun above the horizon: against NOAA 0.0044 degrees altitude, 0.0077 azimuth; against a JPL Horizons subset (upstream's `test/fixtures.json`: 5 places, 5 dates, 100 rows, BSD-2 notice kept in `tests/fixtures/yard/sun/`) 0.048 and 0.011. Below the horizon the refraction models differ by up to 0.17 (JPL) or 0.48 (NOAA); nothing is drawn there. `SUN_SIGMA_DEG` is 0.1. Studio first-frame set: 285,819 B gzip (was 281,868), budget 308,000.

### M5-01 notes: ink and the correction report

The stroke state machine is `createInk` in `yard/interact/freehand.ts` (no DOM, no three.js; a second finger cannot start or extend a stroke; a ray that misses the ground is counted, never guessed). Studio's 3D view uses it in place of its inline code. The restyled report is a Solid component in the Yard HUD (`CorrectionReport.tsx`, tokens, `copy.ts` keys) over a pure model: the engine's headline, correction sentences and flags pass through as written. The UI guide has no dedicated Paint and Draw section, so the look follows §2 tokens and §7 copy: owner to confirm. Studio's own review panel is unchanged until the Yard shell replaces it; the geometry correction stays in the engine (ADR 0024), not ported to TS.

### M5-05 notes: wind and idle pause

The loop gains an ambient mode (`setAmbient`, `input`, `ambientMs`, `IDLE_MS` = 10 s). `ambientMs` is the wind clock and moves only while awake. `wind.ts` (CPU, exact-value tests) and `wind-node.ts` (TSL, lazy chunks only) share one formula; the GPU copy bakes in `WIND_DEFAULT`. Not wired yet: input events, blur/hidden/reduced-motion handling, `windUniforms.time = loop.ambientMs` (M5-06).

### M5-03 render notes: splat and triplanar

`paint-texture.ts` (pure) turns the paint runs into a class window (R8, one texel per 0.10 m cell, offsets in doubles; a window over the device side limit is refused, not cropped). `splat.ts` (lazy, TSL) blends the class colour over the slope colour and samples soft detail noise in three planes where the derived slope is over 20 %, planar elsewhere; the slope is a vertex attribute from the pack's derived slope, so the blend edge sits within one terrain cell of the fold. Colour only: no height changes. Detail noise is procedural (no texture assets), so the "realistic" look waits for M9. Not wired into Studio (M5-06). Phone: unknown.

M5-03 render caveats (cosmetic, owner to confirm): the blend edge sits within one mesh cell of the 20 % fold (several source cells on a decimated pack); the planar/triplanar switch is hard, so the detail noise can show a seam along the 20 % contour; one noise frequency for every class (§8.3 says per class); in the final view paint covers the grey wash that marks inferred ground (paint is a design layer, but the inferred cue is lost under it: decide for M5-06).

### M5-04 notes: near-field grass

`grass-place.ts` (pure) walks the disk (radius 8 m phone, 15 m laptop) around the camera target on the 0.10 m paint lattice: every disk cell owns cap / N of the tier's blade cap and only lawn cells spend it, so the count is the cap times the lawn fraction (integer arithmetic; a half lawn disk gives exactly cap / 2) and no blade can stand on a non-lawn cell. Blades over ground with no height are dropped and counted. `grass.ts` (lazy, TSL) is one instanced draw: a template triangle plus `base` and `seed` instanced attributes, leaned by a seed-based amount and swayed by the shared wind (M5-05). "ID pass" test: the page draws the paint classes flat (splat `id` view) and the blades flat green; no green pixel may lie farther from a lawn cell than the blade reach (lean + wind + half width). `post.ts`'s mask drops `positionNode`, so it cannot serve as the ID pass for instanced geometry. Caps are still the provisional tier numbers (M0-05). Not wired into Studio (M5-06). Re-placing blades as the camera target moves is M5-06 too. Phone: unknown.

M5-04 review notes (owner to decide before M5-06): (1) The radius depends only on phone vs laptop and the cap on the tier, so a laptop on `medium` gets 50k blades over a 15 m disk (about 70 per m², 0.7 per cell) against about 250 per m² on a phone: laptop lawn will look thin. Options: scale the radius with the tier, or set a density target with the cap. (2) The fractional share of blades goes to cells by scan order, which keeps the count exact but makes the extra blades shift when the target moves a cell; a per-cell hash would trade exactness (about 1 % at realistic sizes) for stable placement. (3) A blade is one leaning triangle, not an arch (add a middle vertex pair for a curve). (4) `groundAt` in M5-06 must sample the drawn (decimated, editable) terrain, not the DEM. (5) The pixel test checks render-side placement with a reach tolerance; cell-exact membership is tested in Node.

**M2-11d notes (banded shading in Studio).** The 3-step gradient map moved to `render/bands.ts` (shared). The GPU terrain is a `MeshToonNodeMaterial`; `upgradeLegacy` now turns every plain `MeshLambertMaterial` of the Studio scene (massing, objects) into a banded node material with the same colour, opacity, side and depth write (the estimate hatch is kept). Lines, basic overlays and handles are not lit and are left alone. Deviation from the plan row: `scene/massing.ts` and `studio/objects3d.ts` still construct their Lambert materials (the layering ratchet stays at 5), because `massing.test.ts` and `objects3d.test.ts` assert those colours and opacities before the upgrade; moving the sites behind the registry means rewriting those assertions and is left for the owner to schedule. Review fixes kept as rules: a toon material bands only the direct light, so `upgradeLegacy` replaces Studio's hemisphere light with a flat ambient light of the same mean strength (otherwise a smooth gradient rides on top of the bands); the shadow pass reads `material.userData.lit` (set by the banding pass and the terrain), because the swap made `instanceof MeshLambertMaterial` false for every mesh (`canvas[data-shadow-casters]` is asserted > 0); `banded()` refuses a Lambert with a map, alpha test, flat shading or emissive colour instead of dropping them. The tests use Studio's own lights (sun 1.4 plus hemisphere 1.1): a Lambert sphere shows exactly 3 colours, curved terrain at most 3 against more than 12 for the same terrain smooth. The exact band values (base × 110/180/255) are asserted only on the registry path. Unchecked: how the darkest band and the terminator look with real shadows on the house and trees (needs eyes on a browser).

### M4 notes

- Fence ops: `follow` and `panel_m` are optional params the op API cannot yet set (open). Balanced-pad level is a default, not a measurement.
- Chat compiles to the P2 five kinds only; the new M4 kinds are catalogue-only.
- A plant action is capped at 200 plants; hedge, mass and bed-mass placement refuse more.
- Plants render as form archetypes (one InstancedMesh per form), not per species; 200 plants cost 14 draw calls (CPU count, phone unknown).
- Sun hours (M4-10) run in the kernel worker in 15-minute steps; tree crowns are treated as opaque (more shade than a leafy crown casts), and the result is `{low, high}`.
- Asset pipeline, `toktx` and the Basis transcoder budget: see the M4-06 notes (PR #279).
**M2-11c notes (section faces).** `scene/section.ts` gains the data of a cut face (`sectionProfile`, `cutBetween` between the existing and the design profile, `facingEdges`, `toWorldXYZ`; slab 2.2 m, topsoil 0.45 m); `render/section-view.ts` builds the face from it through the registry (`section_face`/`front_face`, `topsoil`/`topsoil_side`, new kinds `dig_hatch`/`fill_hatch`) with world-space TSL stripes (0.2 m across the stripes, duty 0.35, +45° dig and −45° fill as the viewer sees the face) and a dotted existing-ground line. Tests: node (areas, band thickness, edges per quadrant) and the browser ID pass (4 x 6 pad on z = 0.2·y cut through its centre line: dig and fill within 1 %; stripe share within 2 %; two still renders identical). The ID-pass fixture puts the pad level on a pixel-row boundary: at an arbitrary level the two regions' horizontal edges round differently and the counts differ by about 2 % (a rasterisation effect, not a geometry one). Not in this PR: the dashed outline of the dig hatch (comes with the ink pass, M2-11e), mounting the faces in Studio and rebuilding them when the camera crosses a quadrant (M2-16), WebGPU (unrun).
M2-11c review points kept as rules: faces wind to look out of the heightfield whatever the edge direction (the registry's materials are front-sided; a north edge drawn west to east is a test); `sectionProfile` and `cutBetween` refuse a missing height; heights within 1 mm count as the same ground (`SAME_GROUND_M`); `sectionProfile` takes the slab bottom so both faces meet in one slab; `disposeSectionFace` frees only what the face created. **Open for M2-16:** the profile is sampled every `step` metres, so a vertical pad edge becomes a ramp one step wide (the area differs from the engine's by that ramp: 0.03 m² in the test). Studio must sample on the design raster's lattice, or insert breakpoints, so the hatch is exactly the engine's cut/fill area (UI guide §3.3).

### M4-06 notes: asset pipeline

`viewer/scripts/assets/build.mjs` turns `assets/src/<name>.gltf|glb` plus a `<name>.<ext>.meta.json` sidecar (licence, source_url, author, category, tier) into `assets/<category>/<name>.glb` and `assets/manifest.json` (id, path, sha256, bytes, triangles, licence, source_url, category, tier). A model with no licence is refused. CI checks the manifest only (`tests/yard/test_assets_manifest.py`): CC0-1.0 for props, plants, sounds and textures, OFL-1.1 for fonts, a sha256 and size that match the file, an https source URL. No binary is downloaded by the script or the tests.

Owner decisions needed:
- **`toktx`.** KTX2 textures need the `toktx` binary (KTX-Software) on the dev machine that runs the optimise step. It is a build tool, not a shipped dependency. `@gltf-transform/cli` (already pre-approved) pulls in `sharp`, which downloads a native binary on install; the script uses the CLI only if it is already installed and never installs it.
- **Basis transcoder.** Loading KTX2 in the viewer needs the Basis transcoder WASM. It is not in the WASM budget (230,000 B, which `manifold-3d` already uses). Adding it is a budget change (a line here and in `viewer/bundle-budget.json`); no KTX2 texture ships until then.
- **Asset path.** The spec says `assets/`; the viewer is built to one `index.html` plus a sidecar. Built output goes to `assets/`; the loader (`catalog/assets.ts`) reads it as `yard-assets/manifest.json`, so the Studio server needs a strict GET route mapping `yard-assets/` to `assets/` (not built).
- **Lazy loading.** The manifest is fetched on the first Build drawer open (tested with a fake fetch and with the default fetch: two category loads, one request). A Playwright network-log test needs the drawer mounted in the app; deferred until the shell exists.
- **Categories.** The script handles `.gltf`/`.glb` only (props, plants). Sounds, textures and fonts are allowed in the manifest check but have no build path yet (sounds: M4-11). The texture size is one `--size` (default 1024), not per tier. The KTX tool name (`toktx` or `ktx create`) depends on the pinned `@gltf-transform/cli`; `MeshoptDecoder` size is not yet recorded.
- **Candidates** (nothing downloaded; owner to OK): see `docs/verification/yard-m4.md`, "Assets for the owner to OK".

### M7 decisions (Make it real, 2026-12-02)

Cited as M7 D17 to M7 D20 (M8 also has a D17, above).

| # | Decision | Why |
| --- | --- | --- |
| D17 | **Needs the owner's OK:** the passes for Make it real are rendered in the browser, not by `render_three`. The server stores them with `render_controls.save_controls`. | `render_three` is frozen and needs Playwright plus a `SceneManifest`; no Studio code builds a manifest for the yard. The browser already has the camera and the geometry. The browser capture (`viewer/src/yard/render/passes.ts`, lazy) is built (SURF-makereal) and **still needs the owner's OK on this decision**; it reads depth and object codes back from one float render target (R = axial depth in metres, G = code). |
| D18 | **Needs the owner's OK:** the default provider is `fal-ai/flux-pro/v1/depth`, a fixed price of 50,000 microdollars per call, 1024 by 768, with one grayscale depth image as the only control. The endpoint id, the payload fields and the price were written from the plan and are **not checked against fal** (no network in this work). The project budget is 500,000 microdollars (ten pictures), a placeholder for the owner's figure. | CLAUDE.md: when a source differs from the spec, stop and report. Nothing here was run live. |
| D19 | The AI picture role is `illustrative` (ADR 0026, 0027). Spec §11 lists `decorative` and `concept`; `illustrative` is added there. The watermark text in the pixels is "AI impression — not to scale" (spec §7.5); the HUD pill in `copy.ts` is "AI impression, not to scale". | One word for what must never feed a check or an export. |
| D20 | No Pillow: `slopepack.png` (numpy and zlib) encodes and decodes 8-bit PNGs, and `slopepack.watermark` draws the pill from a 5 by 7 bitmap font into the pixels. | The watermark must be in the picture, at a fixed corner box a pixel test can read. |

**M2-13 notes (cameras in Studio).** D16 is accepted (owner, via the delegating session): `camera-controls` 3.1.2 and `three-mesh-bvh` load as lazy chunks right after the first frame; the first 3D frame uses a plain perspective camera for about one frame, then `CameraRig` takes over (`canvas[data-camera-rig]` is `ready`). `OrbitControls` is gone from Studio. A CameraSwitch ("Look around", "From above", "Walk", words from `copy.ts`) sits top right; `canvas[data-camera]` names the mode. The rig reports input (`controlstart`/`control`/`controlend`) so the on-demand loop draws and calls `rig.update`; at rest nothing is scheduled. Orbit pose is still saved through `onCamera`; Fit and North set the orbit pose. Plan frames the **terrain's** bounding box (the pack has no parcel polygon in the scene's coordinates for the rig), 5 % margin, north up; the Studio test reads `data-plan-corners` against the framing maths within 1 px. That test found a real bug: Plan was drawn **north-down** (the rig put the camera a hair north of the target, so screen up was south); the camera now sits a hair south. Walk puts the eye 1.6 m above the drawn ground (`data-eye-above-ground`, divided by the exaggeration). Known gaps carried from M2-04: no virtual stick (WASD only), Plan has no animated cut, the orbit clamp is relative to a flat plane through the target (on a steep slope the camera can dip under uphill ground), and WebGPU is unrun. Plan's pipeline would need a rebuild for the orthographic depth conversion once post is wired (M2-14).

**M2-13 bundle note.** `rig.ts` must import named classes from three: with `import * as THREE` and a destructure the shared `three` chunk grew from 62 kB to 185 kB gzip and the first-frame set to 406 kB (budget 308 kB); with named imports it is 283 kB again. `camera-controls` 3.1.2 is bundled into the lazy `rig` chunk (11.7 kB gzip, with rig.ts and frames.ts).

**M2-11e notes (ink outline).** `createPost(..., { ink: true, dpr })` adds the outline: a pre-pass (samples 0) writes view normals and an object ID, and the composite compares each pixel with its neighbours one step away (step = round(DPR) device pixels) in depth (relative jump > 0.1), normal (dot < 0.7) and ID (> 0.002). The line is the pixel before the boundary at full strength plus the pixel after it at 0.4: about 1.5 CSS px at DPR 1 and 2. The buffers are read at exact texel centres at a position moved by seeded value noise (cell 24 CSS px, amplitude 1.25 CSS px, `WOBBLE_SEED`), a function of screen position only, so a still camera gives byte-identical frames. With a moving camera the wobble pattern is fixed to the screen, not to the objects (no frame-to-frame boil, but edges slide through the noise). Ink is off by default: the selection-outline tests of M2-06 assert exact pixels. Tests (`tests/viewer/test_yard_ink.py`, WebGL 2, headless): smooth-shape fixture where every edge is an ID edge, so every ink pixel lies within 2.5 px of an ID edge and 98 % of ID edges have ink within 2.5 px, byte-identical twice (both tiers), line colour `--ink`, wobble moves part of the line off the exact edge. **Known limits:** (1) the ID is a hash of the mesh's origin and material colour (per mesh, not per instance: every instance of an `InstancedMesh` shares one), so two meshes built in world coordinates with the same colour share an ID and are told apart by depth and normal only (tested: two quads of one colour at different depths get an ink line at the depth step); the ID is a half-float in [0, 1) compared with 0.002, about 500 bins, so two touching objects collide about 0.4 % of the time, and `fract(sin(x))` hashes differ between drivers; (2) a hard crease inside one object (box corners) draws an ink line (normal edge) that is not an ID edge, which is wanted but outside the plan's "within 2.5 px of an ID edge" wording, so the fixture avoids creases; (3) with ink on, the AO pre-pass runs without MSAA and carries a second attachment; the gold-object test showed the extra attachment changes GTAO's result, so the ID attachment exists only when ink is on; (4) an orthographic camera (Plan) needs the pipeline rebuilt, and so does a DPR change (a window moved to another screen): both are fixed when the pipeline is created, and `dpr` defaults to the renderer's pixel ratio; only DPR 1 is tested; near and far come from the scene camera through own uniforms, because the pipeline's quad is drawn with its own camera; (5) the dashed hatch outline (dig dashed, fill solid) and the 2.5 px gold selection line outside the ink (UI guide §3.7, §3.8) are not drawn; (6) WebGPU unrun.

**M2-13 review follow-ups.** Fixed: WASD now draws on the on-demand loop; Walk re-grounds on an exaggeration change (the eye stays 1.6 above the drawn ground, in drawn metres); the switch is disabled until the rig loads; the camera mode survives a scene rebuild; Plan left-drag pans; the walker keeps its last real ground height off the terrain. Known gaps: Walk samples the existing ground, not the design ground of the active option; Plan resize resets pan and zoom; leaving Plan or Walk returns to the rig's start pose, not the saved orbit; `onCamera` saves on every control event; the Plan test runs at one canvas size, not 390×844. The sloped-ground Walk test checks 1.6 m clearance and the 2× scaling, but both sides use the same ground sampler, so a shared sign error in it would pass.

**M9-01 notes (realistic tier assets).** Realistic textures are KTX2 sets (colour sRGB, normal, ORM) at 1k for phones and the low tier and 2k elsewhere (`textureRes`), tiled triplanar in world space. Files live under repo-root `assets/textures/realistic/{1k,2k}/`, listed in `assets/manifest.json` in the M4-06 record format (category `textures`) with `res`, `kind`, `source_id` and `placeholder` added; `tests/yard/assets_check.py` fails a licence other than CC0-1.0, a missing licence, a hash or byte mismatch, a file over its tier's pixel ceiling and an unlisted file. Until the owner approves the downloads the files are generated 4x4 placeholders (`scripts/assets/placeholders.py`, `placeholder: true`). **Build-time tool proposed (not yet approved, see the 2026-12-03 table): KTX-Software `ktx` CLI** (system binary, Apache-2.0, not an npm dependency, not shipped), because `gltf-transform` (spec §9.3) only compresses textures inside glTF files. KTX2Loader and its helpers are excluded from the priority-1 `three` catch-all group in `vite.studio.config.ts` (a lookahead), so the catch-all cannot pull them into the first-frame chunk; they get no group of their own, because a `three-realistic` group pulled three's core into a statically imported chunk (88 kB gzip, over the budget; M2-01 saw the same with other libraries). `tests/viewer/test_bundle_budget.py` fails if any first-frame chunk contains `THREE.KTX2Loader` or if `realistic.ts` or `sky.ts` stops being a dynamic entry. `basis_transcoder.{js,wasm}` (three examples, MIT/Apache-2.0) are emitted unhashed beside the chunks because KTX2Loader fetches them by name; they load only for compressed KTX2 files. No budget number changes.

**M9-02 notes (realistic sky and post).** `render/post-plan.ts` is the pipeline's node list per look and quality tier (pure data, Node-tested): the low tier is `scene, mask, outline` in both looks (no TRAA, no SSR); realistic medium adds `velocity, traa` in place of SMAA; high adds `ssr`. `render/post.ts` builds from it: `createPost(..., { look })` plus `enableRealistic()`, which imports `TRAANode` and (high only) `SSRNode` lazily (the `three-post` group now matches `tsl/display` and `tsl/utils`, so their helpers stay out of the first-frame `three` chunk), switches the scene pass to MRT (colour and velocity; SSR also normal, metalness, roughness) and composites the outline after TRAA. SSR reflects only paving: pavers and patio set `userData.ssr`; `post.ts` gives exactly those materials an `mrtNode` metalness of 1 when it builds the SSR pass and resets it to `null` on dispose (r187 tests `!== null`; `undefined` breaks the next build). Setting `mrtNode` at material creation left draw buffers without outputs and nothing drew: found by the first browser run). `render/sky.ts` loads `assets/textures/sky/{1k,2k}/sky.ktx2` (RGBA16F, equirect) as background and environment, lazily. `render/look.ts` holds the look in one place, swaps materials by `userData.kind` and the sky, never touches a light, lets the latest request win, and disposes what it loaded when the look goes back, a request is superseded or a load fails. Known deviation: TRAA jitters the whole pipeline, so the mask pass and the 2 px ring move by up to half a pixel between frames. `render/loop.ts` gains `settle(n)` for TRAA's convergence frames (`TRAA_SETTLE_FRAMES` = 16, provisional, unmeasured). **Deviation, Studio:** Studio still draws legacy Lambert meshes with no `userData.kind` and no `RenderPipeline`, so its toggle (`hud/look-toggle.ts`, "Realistic look", unchecked by default) swaps the sky and environment only; materials and TRAA/SSR switch where the M2 registry and post are wired in. **Shadow study:** the sun rig is the same in both looks (unit test: light position, target, intensity, shadow map size, bias and camera bounds are bit-identical before and after; pixel test: the shadow edge rows of a north-south scan are equal in both looks). Shadow-map size differs by quality tier by design (1024, 2048, 4096), so tiers are not compared with each other. No budget number changes: Studio first-frame set 291,277 B gzip (budget 308,000); the KTX2 loader chunk is 24,135 B gzip lazy.

### M3-11a notes: stamp params and concept brushes in the document (owner decisions, 2026-12-03)

- **Terrace params.** A terrace stamp stores `level_m`, `edges` and `batter_ratio`, each `{value, source}`. `edges` is one letter per outline edge: `w` retaining wall, `b` batter. Defaults (all `w`, ratio 3.0) are **written into the stamp when the add op is applied**, labelled `default`, never filled in on read. Reading defaults would let a later change to a default alter an old design's soil numbers with no edit and no provenance. A draft stored before this change gains the two params once, labelled `default`, in `migrate_draft_dict` (version stays 3).
- **One limit, two uses.** A terrace outline has at most 80 edges (`stamps.MAX_EDGES`, `stamps.ts`); `edges` has the same maximum length. A longer outline is refused with "Simplify the outline". Tested at 80 and 81.
- **Brushes have their own list.** Draft v3 gains `brushes` (add op target `brush`, kind `concept_brush`): one stroke per entry so undo stays clean, at most 300 strokes and 50,000 points in all, each stroke at most 500 points. `stamps` keeps its limit of 100. Params: `mode` raise or lower, `radius_m` above 0 to 20, `strength_m` above 0 to 5. `smooth` is refused as `not_implemented`; the UI does not offer it until it is built. Brushes apply last and feed no check.
- **Stored outlines are kept.** A patio drawn before this change may have up to 499 edges. The migration writes `edges` of that length and the stored draft stays valid; the 80-edge limit applies to new terraces and to any op that changes the outline or `edges`. Changing only its level still works.
- **Upgrade effect.** Every stored v3 draft gains `brushes: []` and the terrace defaults, so its op-log digest changes once and the op log restarts once on first open (as in ADR 0030).
- **Brushes and checks.** A draft with only brushes passes `write_options` and the checks ignore the brushes, as the spec says; the truth chips will say so in M3-11b.
- No new dependency. `schema/design_ops.schema.json` gains the `brush` target; the TypeScript types and pydantic models are regenerated.
- Engine half (separate PR): `options.gpkg` layers, grading specs, `checks.json`, usable area (a stamp pad is level ground and counts, labelled "surface not chosen yet"; a line is added to ADR 0028).

### M3-11b notes: the Shape surface (2026-12-03)

- **The preview runs on the main thread** in the lazy `render.ts` chunk, once per animation frame with the newest state winning. Spec §4.2 and §6.4 say Worker; the kernel worker has no grade op and is not wired into the app. `gradePreview` is the single seam to move later. Software-GL timings are not a gate.
- **Engine numbers count as current only when** the engine says `current`, the check ran on the very document object now in the store, and the design is saved. Otherwise the chips show the preview with a `~` badge. An engine `unknown` is never replaced by a preview number.
- **Volumes in the preview come from the designed stamps only**, as `check._stamp_option` does; concept brushes are drawn, counted as concept area, and never feed a number.
- **`vite.studio.config.ts` sets `worker.format = "es"`** so the wall-solids worker can import manifold lazily (as `vite.yardtest.config.ts` already does). The WASM budget is unchanged (230,000 B gzip) and is also checked in the Studio build.
- **`Ground` gains `sigmaV`**, the worst `sigma_v_m` among the DEM's status classes in the pack's provenance; null disables contours, flow arrows and dig/fill in the panel, with a reason. No dependency and no chunk budget changed.

**M2-14 notes (post in Studio).** `scene3d.ts` loads `render/post.ts` (GTAO, ink outline, selection ring) with a dynamic import after the first frame; until it arrives, and if it fails (`data-post="failed"`, console error), the scene draws plain. One key (renderer, camera, DPR) decides when the pipeline is rebuilt: a recovered renderer, the Plan (orthographic) switch and a DPR step each build a new one. Medium and high tiers draw GTAO plus ink (`data-post="gtao+outline"`); low draws the ink and ring only (`"outline"`), with no GTAO. No SMAA is enabled in Studio, and TRAA/SSR stay off (the realistic look gets the stylized post over its sky until the material registry is wired in). The `three-post` chunk group in `vite.studio.config.ts` is removed: once `GTAONode` was reachable it pulled three core into a static chunk and the first-frame set to 339 kB; without the group the dynamic import splits it (first-frame set 293,653 B gzip, lazy `three` split 47,982 B, `post` 2,251 B). Known gaps: GTAO with the orthographic Plan camera and lines in the ink pre-pass are unchecked by eye; shadow cost per extra scene pass is unmeasured on phones; no E2E for a DPR rebuild.

**M2-14 review follow-ups.** Fixed: the GTAO node is now disposed with its pipeline (each rebuild leaked a target, a noise texture and a material); the rebuild key uses the rounded DPR (the ink step), not every 0.25 step; the pipeline waits for the camera rig so it is not built for the throwaway camera; a throw in `post.render()` resets the render target before the plain fallback; `data-post-adapter` counts adopted renderers and the recovery test asserts it. Known gaps: low tier still builds the ink pre-pass (three scene renders per frame; the owner may want ink off there); the fallback covers load failures and synchronous throws only (WebGPU validation errors are asynchronous); no pixel check that the outline is drawn; the wobble scale uses the DPR at build time.

**M2-15 notes (measure in Studio).** A two-click Measure toggle (Orbit and Plan; off in Walk; Escape clears) reads the full-resolution terrain through `measure.ts`, with a sigma per end from `pack.provenance.dem[basis].sigma_v_m` (an inferred end carries the larger inferred sigma; the combined rise is their root sum of squares). The distance is shown as `designed` with no ± (the user chose the points). The readout is a `.massing-label` holding TruthChips, mounted from the lazy `yard-hud` dynamic entry (Solid, TruthChip, measure-model): first-frame set 295,971 B gzip (budget 308,000), `yard-hud` 15,469 B lazy. `vite.studio.config.ts` gains the solid plugin and no chunk group for `src/yard/hud/` (a group would pull Solid into the first frame through copy.ts). Picks divide the exaggeration out, so 2× still measures true heights. Known gaps: the E2E checks heights against the flat fixture and the slope against its own rise, not against a DEM resample; the readout is not repositioned to avoid overlap.

**M2-17 notes (fonts).** The owner approved downloading Young Serif (400) and Atkinson Hyperlegible (400, 700), and only those. They are `@fontsource/young-serif@5.3.0` and `@fontsource/atkinson-hyperlegible@5.3.0` from jsDelivr (latin subset, SIL OFL 1.1), 61,724 B of woff2 in all, stored under `assets/fonts/<family>/` rather than `viewer/src/yard/hud/fonts/` (UI §2.3 is updated) so the manifest and its M4 checker cover them. Each family has an `OFL.txt` taken from the pinned fontsource LICENSE (not google/fonts `main`, which is unpinned). Sources, versions, sha256 and sizes are in `assets/manifest.json` and pinned in `tests/yard/test_font_assets.py`. `fonts.css` is imported only by the lazy Yard app (`?ui=yard`), so classic Studio never fetches a font; there is no preload yet (UI §7 asks for one on the two above-the-fold weights). The font bytes are outside the JS gzip budget (woff2 is already compressed). Known gaps: the OFL notice is not emitted beside the built woff2 files (it is in the font name tables; decide before a Yard ships inside a delivered pack); the upstream files were not re-fetched to compare.

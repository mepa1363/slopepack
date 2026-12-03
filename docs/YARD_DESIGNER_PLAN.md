# Yard Designer: implementation plan

For: the coding agent building [YARD_DESIGNER_SPEC.md](YARD_DESIGNER_SPEC.md) under
[ADR 0029](adr/0029-yard-designer-stack-and-budgets.md), with the look and interactions in
[YARD_DESIGNER_UI.md](YARD_DESIGNER_UI.md). Follow `CLAUDE.md` and spec §0.

Each task below is one GitHub issue and one PR. Each names its **exact-answer test**,
which you write first. IDs are stable; use them in branch names (`yard/M3-04-cutfill`).

---

## Milestone map

```
M0 Foundations ──► M1 Document & ops ──► M2 Yard in 3D ──┬─► M3 Shape (grading) ──┐
                                                          ├─► M4 Build & Plant ────┼─► M6 Options, starters, chat
                                                          └─► M5 Paint & Draw ─────┘          │
                                                                                               ▼
                                         M9 Realistic tier ◄── M8 Reality capture ◄── M7 Make it real & photos
```

| Milestone | Maps to HOMEOWNER_PLAN | Outcome the owner can see |
| --- | --- | --- |
| M0 Foundations | new P0′ | Same viewer on r187/WebGPU, faster, budgets in CI, bake-off numbers |
| M1 Document & ops | extends P2/P4 | Undo/redo, branches and autosave of a Draft v3 (no new visuals) |
| M2 Yard in 3D | P1 finish | Stylized yard, three cameras, sun and shadow for any date and time, truth chips |
| M3 Shape | new (slopes) | Terraces, walls, steps, paths, berms with live cut/fill |
| M4 Build & Plant | P2 | Catalogue, ghost placement, decks, fences, plants with growth |
| M5 Paint & Draw | P3 | Freehand beds and paths, ground paint, grass, wind |
| M6 Options, starters, chat | P4 | A/B/C compare, starter layouts, chat edits |
| M7 Make it real & photos | P5 | Photoreal impressions, design over the owner's photos |
| M8 Reality capture | P6 | LiDAR fit and splat backdrop |
| M9 Realistic tier | new | PBR look on capable devices |

M3, M4 and M5 can run in parallel after M2. Each depends only on M1 and M2.

---

## Baseline: what already exists

P1–P4 were merged on 2026-12-01. Yard Designer starts from them. "Port" means move the code
into `viewer/src/yard/*` (or extend the Python module) with its tests, then delete the old
path in the same PR.

| Built in | What | Where | Yard Designer task |
| --- | --- | --- | --- |
| P1a/P1b | House massing, tree candidates, eave confirmation | `structures.py`, `viewer/src/studio/massing.ts`, `structures-view.ts` | M2-03 port |
| P2 | Objects (deck, pergola, fire pit, planting, fence), Draft v2, object checks and edits | `objects.py`, `object_checks.py`, `object_edits.py`, `studio/design.py`, `viewer/src/studio/objects3d.ts`, `object-panel.ts`, `selection.ts` | M1-02 (v3), M4-03/04 port and restyle |
| P3 | Freehand drawing per ADR 0024 | `viewer/src/studio/drawing.ts`, `draw-panel.ts` | M5-01 port |
| P4 | Options A/B/C API, option summary (ADR 0028), chat to typed ops (ADR 0025, Sonnet) | `/options`, `option_summary.py`, `editops.py`, `viewer/src/studio/chat-panel.ts`, `option-cards.ts`, `summary-text.ts` | M6-01/02/04 port and extend |

Already true, so not repeated as tasks: the grounded-number rule, the chat provider and its
fixtures, the v1 → v2 draft migration, and the five P2 object kinds' checks.

---

## Definition of done (every PR)

- [ ] The exact-answer test was written first, fails before the change and passes after.
- [ ] `uv run pytest -q`, `ruff check`, `ruff format --check`, `cd viewer && npm run typecheck && npm test && npm run build` all pass.
- [ ] The bundle budget test passes (after M0-03), or the PR edits ADR 0029 with the reason.
- [ ] No number is shown without a status badge and provenance (spec §11).
- [ ] Placeholder rules return `unknown`, never `pass`.
- [ ] The contractor path (`slopepack run`, Studio S01–S06 journeys) still passes its tests.
- [ ] Docs are updated where behaviour changed: spec, runbook, ADR.
- [ ] Any UI change matches [YARD_DESIGNER_UI.md](YARD_DESIGNER_UI.md) (tokens, components, copy) and has screenshots in the PR, at desktop and at 390×844, from `?renderer=webgpu` and `?renderer=webgl`.

---

## M0 Foundations

| ID | Task | Exact-answer test | Done when |
| --- | --- | --- | --- |
| M0-01 | ADR 0029 is accepted. Update `CLAUDE.md` (stack, dependency list, budget wording) and `HOMEOWNER_PLAN.md` (link to this plan, mark open decision 3 resolved by ADR 0029). | `tests/test_docs_links.py`: every relative link in the four docs resolves. | Docs merged |
| M0-02 | Upgrade three r170 → r180 → r187 (two PRs if the diff is large), with `@types/three` to match. Fix breaking changes. Keep `WebGLRenderer` in this step. | Existing `tests/viewer/*` and `tests/test_render_three.py` goldens pass. If pixel hashes change, re-baseline only the RGB/clay hashes, keeping depth and ID identical, and record the reason in the PR. | Studio and the packaged viewer run on r187 |
| M0-03 | Replace `test_bundle_size.py` with `test_bundle_budget.py`: gzip per chunk, an initial-chunk set read from the Vite manifest, and budgets from ADR 0029. | A synthetic manifest fixture with chunks of known sizes (100 kB, 301 kB) yields exactly one failure, naming the 301 kB chunk. | CI enforces budgets |
| M0-04 | `yard/render/adapter.ts`: create the renderer via `three/webgpu`, `await renderer.init()`, and expose `backend: "webgpu" \| "webgl2"`. Support `?renderer=webgl`. Add an on-demand frame loop (`loop.ts`: `invalidate()`, tween registry, idle stop). | Node test with a fake clock: 3 `invalidate()` calls in one tick → exactly 1 frame. No invalidation for 1 s → 0 frames. | Existing scene renders through the adapter on both backends |
| M0-05 | Bake-off scene `viewer/bakeoff.html`: the owner's lot terrain at 512², house massing, 200 instanced plants (10 species), 50k-blade TSL grass patch, 1 shadow map, GTAO. Run under both backends. Extend `scripts/measure_perf.py` with `--page bakeoff --renderer webgpu\|webgl`. | `test_measure_perf.py`: software WebGL produces `unknown` with a reason (existing rule) for both renderer values. | Numbers from 3 devices (laptop, iPhone on iOS 26, mid-range Android 13) plus one pre-iOS-26 iPhone on the WebGL fallback, recorded in `docs/verification/yard-bakeoff.md`. ADR 0029 updated with the backend decision and the locked initial budget. |
| M0-06 | Quality tiers and adaptive DPR (`render/tiers.ts`), with hysteresis. | Feed a frame-time series [40 ms × 30, 12 ms × 120] → DPR steps down once, then up once, never oscillating within 2 s. | Tier is shown in a dev overlay |
| M0-07 | `stats-gl` and the three.js Inspector behind `?debug=perf` (dev builds only). | Production build: the bundle analysis contains no `stats-gl` module. | — |

**M0 gate:** the bake-off recorded, the backend decided, budgets locked in ADR 0029, and nothing regressed.

---

## M1 Design document and ops

| ID | Task | Exact-answer test | Done when |
| --- | --- | --- | --- |
| M1-01 | `schema/design_ops.schema.json` (spec §4.3) and codegen: `npm run gen:ops` → `yard/doc/ops.ts`, and `uv run python scripts/gen_ops.py` → `src/slopepack/design_ops_models.py`. A CI check verifies the generated files are current. | A fixture with an extra field and one with an unknown `op` are each rejected by **both** the TS validator and pydantic. A valid fixture is accepted by both. | Shared schema in CI |
| M1-02 | Draft v3 in `studio/design.py`: adds `stamps`, `plants`, `paint` to the existing v2 (`objects`, `options`). Migration v2 → v3 (v1 goes through the existing v1 → v2 first). P2 `planting` objects stay objects (planting beds, ADR 0029 D2); `plants` starts empty and a plant may carry an optional `bed_id`. A v3 file read by v2 code is refused. | The existing v2 fixture opens as v3 with identical features and objects (compared item by item, plantings included), empty `stamps` and `plants`, and an unchanged ADR 0028 option summary. A v1 fixture reaches the same result. `version: 4` is refused with a clear error. | — |
| M1-03 | `design_ops.apply(draft, op) -> draft` in Python, and `applyOp` in TS, with the same semantics. Tombstones on remove. Atomic batch. | `tests/fixtures/yard/ops/basic.json`: add terrace → update `level_m` 1092.40 → remove → the expected document after each step, compared as sorted-key JSON. It is byte-identical in Python and TS. | Parity runner `viewer/tests/yard/parity.test.ts` and `tests/yard/test_parity.py` |
| M1-04 | Op log, cursor, undo/redo, snapshots every 50 ops, and branches A/B/C (`history.ts`, `branches.ts`). | 120 ops, undo 70, redo 20 → the document equals a fold of the first 70 ops. A new op after undo truncates redo (`canRedo === false`). Copy A → B then edit B → A unchanged. | — |
| M1-05 | API: `GET /projects/<id>/design` (draft, log, revision) and `POST /projects/<id>/design/ops` `{expected_revision, ops[]}` → `{revision, engine_values, checks}`. Returns 409 on conflict. Persist `design/oplog.jsonl`. | Studio test: two clients post with the same `expected_revision` → the first gets 200 and revision n+1, the second gets 409 with `current: n+1`. | — |
| M1-06 | `yard/engine/sync.ts`: optimistic local apply, debounced post (300 ms or on commit), rebase on 409, and offline queue. Engine values replace previews by id. | A fake server replies 409 once → the client rebases and re-posts, and the final document equals the server's. | — |
| M1-07 | Compile validated P4 chat replies (`editops.py`) into design ops with `origin: "chat"`, so chat edits share undo and branches. The grounded-number rule stays in `editops.py`, unchanged. | Each existing P4 chat fixture compiles to the expected design ops (golden JSON), and applying them gives the same draft the P4 path gives today. Every existing ADR 0025 test still passes. | — |

**M1 gate:** parity suite green, undo and redo work through the API, autosave survives a reload.

---

## M2 Yard in 3D (stylized)

| ID | Task | Exact-answer test | Done when |
| --- | --- | --- | --- |
| M2-01 | Terrain: grid mesh plus float height texture, TSL `positionNode`, and a CPU height mirror. The phone/laptop vertex caps come from the tier. Add the HRDEM context skirt. | Synthetic plane z = 0.2·y on a 0.2 m grid: the BVH raycast straight down at (3.0, 7.0) returns z = 1.400 ± 0.001 m. | Owner lot renders on both backends |
| M2-02 | `MaterialRegistry` with the stylized tier: banded diffuse, palette atlas, per-class ground colours. Geometry never references a material directly. | A unit test asserts every `kind` in `catalog/kinds.ts` and every paint class resolves for tiers `stylized` and `realistic` (realistic may alias to stylized until M9). | — |
| M2-03 | Port `massing.ts` (house, tree candidates, fence path) to `yard/scene`. Trees go to `InstancedMesh2`. Keep the labels and sigma behaviour from P1b. Delete the old modules. | The existing `tests/viewer/test_massing.py` and `viewer/tests/massing.test.ts` pass against the new modules (imports updated only). | Old `studio/massing.ts` removed |
| M2-04 | Cameras with `camera-controls`: Orbit (default dollhouse, polar clamp so the camera cannot go below ground), Plan (orthographic top-down), Walk (eye height 1.6 m above the design ground, WASD or a virtual stick). 400 ms transitions. | Plan mode: the parcel bounding box projects with 5 % margin on a 1280×800 and a 390×844 canvas. Corner pixels are within 1 px of the expected values. | — |
| M2-05 | Sun: `src/slopepack/sun.py` (NOAA reference), `render/sun.ts` (suncalc + ENU conversion per spec §8.4), a parcel-fitted ortho shadow frustum, and the TimeBar (hour and month). | Calgary 51.0447 N, −114.0719 W, 2026-06-21 at solar noon: altitude within 0.1° of NOAA in both implementations, azimuth 180° ± 0.5°. The ENU vector has N < 0 and U > 0. At 18:00 local the azimuth is in (225°, 315°). | — |
| M2-06 | Post: `RenderPipeline` with GTAO (half resolution), outline (selection), SMAA. Disabled on the `low` tier. | Render a selection fixture: the outline mask covers exactly the selected object's ID pixels dilated by 2 px (checked via the ID pass). | — |
| M2-07 | `labels.ts` (CSS2D) and `TruthChip.tsx`: status badge, ± or low–high, provenance popover, preview styling. | Rendering a chip for `{v: 3.6, lo: 3.1, hi: 4.1, status: "designed"}` produces the text `3.6 m³ (3.1–4.1)` and badge `D`. A preview renders `~3.6 m³` in italics. | — |
| M2-08 | Measure tool (Plan and Orbit): point-to-point distance, height difference and slope. | On the z = 0.2·y plane, from (0,0) to (0,10) → horizontal 10.00 m, Δh 2.00 m, slope 20.0 %. | — |
| M2-09 | `slopepack serve --lan`: read-only packaged viewer, token in the URL fragment, Host check. | Wrong token → 403. A POST to any path → 405. | Owner opens the yard on a phone |
| M2-10 | HUD shell per [UI doc](YARD_DESIGNER_UI.md) §2, §4 and §5.1–5.3: `tokens.css`, self-hosted fonts (OFL, in the asset manifest), AppHeader, VerbRail, OptionRibbons layout, and the desktop, tablet and phone layouts. | A contrast test computes WCAG ratios for every text/background token pair in UI doc §2.1 and fails below 4.5. Playwright layout test at 390 × 844: the verb grid sits in the bottom 160 px and nothing overflows horizontally. | Screenshots match the mockups' shell |
| M2-11 | Storybook renderer (UI doc §3): banded shading, ink outline pass with seeded wobble, the cut-open diorama section meshes with topsoil band and dig/fill hatches, and the render-only height exaggeration (1×, 1.5×, 2×). | Synthetic plane z = 0.2·y with a 4 × 6 pad: in the ID pass, the section's dig-hatch pixels and fill-hatch pixels are equal in area (±1 %). At 1.5×, a raycast down at (3, 7) still returns z = 1.400 ± 0.001. Two renders with a still camera are byte-identical (no shimmer). | Both backends |
| M2-12 | `copy.ts` (UI doc §7) and the number formatters and badges (§6). | Formatter table tests: 18.04 m³ → "18.0 m³"; a range of 15.8–20.2 → "likely 15.8 to 20.2 m³"; a preview → "~18.0 m³"; unknown → never "0" or "–". A test fails if the HUD renders a string not found in `copy.ts`. | — |

**M2 gate:** the owner recognises the yard. First render ≤ 3 s phone / 1.5 s laptop. Orbit budgets pass on the test devices.

---

## M3 Shape: grading stamps on slopes

| ID | Task | Exact-answer test | Done when |
| --- | --- | --- | --- |
| M3-01 | `yard/kernel` raster ops plus `kernel.worker.ts` with transferable buffers. Protocol versioned (`protocol.ts`). | A round-trip of a 512² Float32Array through the worker yields identical bytes, and the original buffer is detached (transferred, not copied). | — |
| M3-02 | `grading.py` and `kernel/stamps.ts`: `terrace` with `edge: wall` on all sides (no batter). | Plane z = 0.2·y, 0.2 m grid, a 4 m × 6 m pad centred at y₀ = 10 with level 2.0: every inside cell has design = 2.000. Outside cells are unchanged. Exact in both implementations. | — |
| M3-03 | Batter edges: daylight at `batter_ratio` H:V to the existing ground. | A flat ground at z = 0 with a 4 × 4 pad raised to 1.0 and a 3:1 batter: the batter footprint extends 3.0 m from each edge. The cell centre at 1.5 m out has design height 0.5 ± 1e-9. | — |
| M3-04 | Cut/fill: the engine reuses `design.cut_fill` on the design raster. The kernel preview uses the prism sum. Chips use the engine sigma method for low–high. | The M3-02 setup: **cut = 3.600 m³ and fill = 3.600 m³ exactly** (prism sum over 20 × 15 cells per half: 22.5 × 0.2 × 0.04 × 20). Python and TS agree to 1e-9. | Parity tolerance (spec §6.4) enforced |
| M3-05 | `wall` stamp and the terrace wall edges produce `wall` objects. Heights come from `design.wall_heights`. The rule chip uses `retaining_wall.permit_height_m`. | Plane z = 0.2·y, a pad on y ∈ [0, 5] at level 1.0, with a downhill wall at y = 0: wall height 1.00 m along its length → `pass` against 1.2 (`default` status shown). At level 1.4 the height is 1.40 → `fail`, labelled "needs a permit / professional review". | — |
| M3-06 | Wall and step solids: `solids.worker.ts` with `manifold-3d` (core import only, lazy). Preview geometry is shown until the solid arrives. | A solid wall 5 m × 0.2 m × 1.0 m → manifold volume 1.000 m³ ± 1e-6 and `isManifold === true`. | WASM loaded only after the first wall commit (network log test) |
| M3-07 | `steps` stamp: riser count, landings, solid. | Δh = 1.02 m with max riser 0.17 → 6 risers of exactly 0.170 m and 5 treads; run 1.50 m at a 0.30 m tread. `riser_m` rule chip: `unknown` (placeholder). | — |
| M3-08 | `path` stamp: drape, cross and long slope, optional regrade. | On z = 0.2·y, a path along the x-axis reports cross-slope 20.0 % → amber against 2 %. A path along the y-axis reports a long slope of 20.0 % and a cross-slope of 0.0 %. | — |
| M3-09 | `berm` / `swale`. | Flat ground, a berm with height 0.5 and width 2.0: the centreline is 0.500 and the edges are 0.000 (cosine profile). | — |
| M3-10 | Overlays: slope heat-map, cut/fill map (white within ±sigma), contours (interval ≥ 2·sigma), flow arrows on the design raster. | Plane z = 0.2·y: every interior cell is in class 10–20 %. A sigma of 0.15 m gives a contour interval of 0.30 m or more. | — |
| M3-11 | Shape interaction: draw a pad (Plan: click corners, or drag a rectangle), drag the level handle (snaps 0.05 m), toggle the edge type per edge, plus the concept brush (labelled `concept`). Ground eases to the new level over 250 ms. | The handle drag produces exactly one undo step (coalesced). The concept-brush cells are excluded from `cut_fill` (fixture: a brush-only draft → cut = fill = 0 with the reason `concept`). | p95 ≤ 100 ms ghost latency, ≤ 150 ms phone stamp→chip |

**M3 gate:** the owner builds a terrace with a wall and steps on their own slope, the numbers match the engine, and the walls over the screen are flagged.

---

## M4 Build & Plant

| ID | Task | Exact-answer test | Done when |
| --- | --- | --- | --- |
| M4-01 | Catalogue drawer (`Catalogue.tsx`) with six verbs, thumbnails rendered at build time from the builders, and keyboard 1–6. | An accessibility test: every catalogue item has a name, a role and focus order. | — |
| M4-02 | Ghost placement (`ghost.ts`, `snap.ts`): terrain snap, house-frame grid (ADR 0024 frame), edge snap 0.3 m, R to rotate 15°, Alt to free. Tint by preview rule status. | In a house frame rotated 20° from ENU, a pointer at a frame-local (1.13, 2.38) snaps to (1.25, 2.50) in the frame, and its ENU conversion matches the expected doubles to 1e-9. | — |
| M4-03 | Port the P2 deck from `objects3d.ts` into `yard/scene/builders/deck.ts` and restyle it (UI doc §3): level top from the uphill edge, joists, boards, legs to ground, optional rail. Python deck clearance already exists (P2); keep it. | A 4 × 3 m deck on z = 0.2·y, with the long side along x, uphill edge at y = 3, and `top_m_above_ground` 0.3 at the uphill edge → top level 0.900. The far-end clearance is 0.900 at y = 0. Posts along both long edges at spacing ≤ 1.8 m: 3 spans → 4 per edge → exactly 8 posts. | — |
| M4-04 | Port the P2 `pergola`, `fence` and `fire_pit`, adding fence `step` and `rake` and the fire-pit implicit pad. Add the new kinds `planter`, `bench`, `shed_pad`, `play_area` with their checks. | A fence on z = 0.2·y from (0,0) to (0,10) with `follow: step` and a 2.4 m panel → 5 panels (4 × 2.4 + 1 × 0.4), each with a level top. Panel 1's top equals the ground at its uphill post plus `height_m`. | — |
| M4-05 | Handles (`handles.ts`): rotate ring, edge-resize arrows, height arrow, and the Precise panel. | Resizing the deck edge by a 0.37 m drag with snapping → width + 0.25 (snap) and one `update` op with `delta_width_m: 0.25`. | — |
| M4-06 | Asset pipeline: `scripts/assets/build.mjs` (gltf-transform Meshopt + KTX2), `assets/manifest.json`, licence test. The first props are bench, table set, BBQ and lounger (Kenney/Quaternius CC0). | `test_assets_manifest.py`: a fixture asset with a mismatched sha256 fails, and one with a missing licence fails. | Props load lazily on the first Build drawer open (network log test) |
| M4-07 | Species catalogue (`species.ts`, about 40 Calgary-hardy species, with a `default` source column) and a build-time ez-tree bake to LOD GLBs plus billboards. | Growth curve: scale(age = years_to_mature) = 1.000, scale(0) = `sapling_fraction`, monotone non-decreasing over 0–30 years. | — |
| M4-08 | Plant placement (single, hedge along a line with spacing, mass planting in a polygon or a planting bed by density, which sets `bed_id`), plus existing-tree confirm, remove and set species. | A hedge on a 10.0 m line with 0.75 m spacing → 14 plants (floor(10/0.75)+1), the first at 0 and the last at 9.75. | — |
| M4-09 | Years and month sliders: instance scale and colour uniforms only. | Changing years from 0 to 10 does not change the geometry buffer count (the test counts `BufferGeometry` allocations = 0). | — |
| M4-10 | Sun-hours map (Worker): 15-minute steps, occluders are the terrain, house and tree crowns. Plant sun-fit chips. | A flat open site with no occluders on 2026-06-21 in Calgary: sun-hours equal the NOAA day length within 15 minutes. A cell just north of a 6 m wall at noon is shaded. | — |
| M4-11 | Juice: placement pop, grow-in, sound set (`audio/sfx.ts`, CC0 sounds, mute persisted), and `prefers-reduced-motion`. | With reduced motion, tween durations are 0 and the commit still invalidates exactly one frame. | — |

**M4 gate:** two options built with no typed numbers (spec §13.2). 200 plants stay inside the phone draw-call budget.

---

## M5 Paint & Draw

| ID | Task | Exact-answer test | Done when |
| --- | --- | --- | --- |
| M5-01 | Port the P3 freehand drawing (`drawing.ts`, ADR 0024) into `yard/interact/freehand.ts` and restyle its correction report (UI doc). | The ADR 0024 test verbatim: a noisy 4 × 6 rectangle → the exact polygon. A 10° rotation is not squared. A 0.6 m gap stays open. | — |
| M5-02 | Drawn shapes become beds, paths, patios, lawns and fences (the user picks after drawing). | A closed stroke chosen as "patio" emits one `batch` with a `terrace` stamp (level = mean ground) plus paint `pavers`. One undo removes both. | — |
| M5-03 | Paint raster (0.10 m), brush ops, TSL splat blend, triplanar sampling on cells over 20 %. | Painting a 1.0 m-radius disk at the origin marks exactly the cells whose centres are within 1.0 m (count = expected integer from the fixture). | — |
| M5-04 | Near-field grass (TSL, instanced, lawn cells only, radius 8 m phone / 15 m laptop), blade caps by tier. | On a fixture with 50 % lawn cells, the blade count equals the tier cap × the lawn fraction within the radius (± 1 %). No blades on non-lawn cells (checked via the ID pass). | — |
| M5-05 | Global wind field shared by grass, shrubs and trees. It pauses after 10 s idle. | Fake clock: 10.1 s of no input → the loop stops requesting frames. | Phone orbit budget still passes with grass on (`medium` tier) |

---

## M6 Options, starters, chat

| ID | Task | Exact-answer test | Done when |
| --- | --- | --- | --- |
| M6-01 | Option ribbons (UI doc §6.2) over the existing `/options` API: A/B/C tabs, rename, duplicate, delete with undo. | Duplicate A → B, delete B, undo → B is restored with the same ids. | — |
| M6-02 | Compare (UI doc §6.11): port `option-cards.ts` to split view with synced cameras. The totals table starts from the ADR 0028 summary and adds the spec §7.1 rows. | The totals for the fixture options match `checks.json` (including `summary`) exactly: the same numbers, not recomputed in TS. | — |
| M6-03 | `starters.py`: three deterministic layouts as `template` ops. | Same lot and seed → identical sha256 of the op list. The flat synthetic lot yields 3 layouts whose ops all validate and apply. | New project offers three starters |
| M6-04 | Port `chat-panel.ts` into the Yard HUD with the pending-diff UI (ghosted preview, accept, reject; UI doc §6.12). Add stamps and new kinds to the chat schema only once their checks exist. | Existing ADR 0025 tests still pass. A fixture "make the patio 2 m wider" shows a ghost, and Accept adds exactly one `batch` to the log with `origin: "chat"`. Reject adds nothing. | Live use requires `ANTHROPIC_API_KEY`. Absent → chat hidden with a reason (as today) |
| M6-05 | History scrubber UI (timeline of ops by origin icon: hand, chat, template). | Scrubbing to index k shows the document equal to fold(ops[0..k]). | — |

---

## M7 Make it real & photo overlay

| ID | Task | Exact-answer test | Done when |
| --- | --- | --- | --- |
| M7-01 | Unfreeze `image_providers`, `fal_images`, `render_controls` and `image_experiments` (edit the frozen boundary test, cite ADR 0029). | `test_frozen_boundary.py` passes with the updated lists. The negative test still fails as designed. | — |
| M7-02 | "Make it real": current camera → offline passes → a prompt per region from the object kinds and paint → fal FLUX depth (default) → watermarked image stored with the input hashes. Budget gate with a confirm dialog showing the price. | The stored record binds the camera, revision and pass sha256 values. The image contains the watermark (pixel check in a fixed corner region). Budget exhausted → the request is refused with no network call (recorded-fixture test). | — |
| M7-03 | Photo overlay per ADR 0026 (`slopepack.camera`, `project_to_pixel`, EXIF intrinsics, pose solve). The design is drawn over the owner's photo. | The ADR 0026 held-out error tests. A synthetic camera reprojects known points with < 0.5 px error. | Held-out ≤ 10 px on the owner's photos, else `unknown` |

---

## M8 Reality capture

| ID | Task | Exact-answer test | Done when |
| --- | --- | --- | --- |
| M8-01 | LiDAR scan field trial through the existing 4-parameter fit (ADR 0012), shown as a toggleable layer. | The existing scan-fit tests, plus: a synthetic scan with a known (x, y, z, heading) offset recovers it within 1 mm and 0.01°. | Gate 2 residuals on the owner's lot |
| M8-02 | Splat "reality view" spike: Spark 2 in a separate WebGL-only view, with float32-centre ExtSplats aligned to the pack origin. Backdrop only. | An alignment test with 4 surveyed points: the RMS residual is reported with sigma. Splats never write the terrain (doc unchanged after a session). | Written finding in `docs/research/` |

---

## M9 Realistic tier

| ID | Task | Exact-answer test | Done when |
| --- | --- | --- | --- |
| M9-01 | Realistic MaterialSpecs (ambientCG ground sets, timber, concrete, stone) as KTX2 at 1k for phones and 2k for laptops. | Every registry entry resolves for `realistic` with no alias to stylized. The texture-size test passes per tier. | — |
| M9-02 | HDRI sky (Poly Haven, 1k phone / 2k laptop), TRAA, optional SSR on pavers, all tier-gated. | On the `low` tier, the pipeline node list contains none of TRAA or SSR. | Owner toggles Stylized ⇄ Realistic; shadow study identical across tiers |

---

## Risks and mitigations

| Risk | Mitigation |
| --- | --- |
| WebGPU slower or buggy on some phones | M0 bake-off gate, `?renderer=webgl`, CI runs both backends |
| iOS Safari memory kills (reload loop) | GPU memory budget, KTX2 only, dispose on option switch, one lot in memory, test on the oldest supported iPhone |
| TS/Python divergence | Shared schema plus codegen, the shared fixture parity suite, engine values always replace previews |
| Bundle creep | Per-chunk gzip budgets in CI, lazy categories, build-time-only tools |
| Asset licence drift (Quaternius QAL, Poly Pizza CC-BY) | CC0-only rule, manifest with source URL and licence, CI licence test |
| Homeowners trusting AI images as plans | Watermark, `illustrative` role, never fed to checks or exports as geometry |
| Rules wrongly shown as pass | Placeholder → `unknown` tests per kind (ADR 0023 pattern) |

---

## Kickoff prompt for the coding agent

> You are building Yard Designer in the slopepack repo. Read `CLAUDE.md`,
> `docs/YARD_DESIGNER_SPEC.md`, `docs/adr/0029-yard-designer-stack-and-budgets.md`,
> `docs/YARD_DESIGNER_UI.md` and `docs/YARD_DESIGNER_PLAN.md`, in that order. The mockups in
> `docs/design/yard-designer/` are the visual reference for every UI task. Work milestone by milestone, starting at M0-01.
> For each task: open one GitHub issue with its ID and title, create the branch
> `yard/<ID>-<slug>`, write the exact-answer test from the plan first and show it failing,
> implement, satisfy the Definition of done, and open a PR that names the issue. Never
> add a dependency outside spec §10 without editing ADR 0029 in the same PR. If reality
> differs from the spec (an API, a size, a browser limit), stop, write it down in the PR
> and the ADR, and ask before working around it. After each milestone gate, write a short
> report in `docs/verification/yard-<milestone>.md` with measured numbers and screenshots.

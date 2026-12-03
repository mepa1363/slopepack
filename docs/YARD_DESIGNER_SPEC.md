# Yard Designer: product and technical specification

Status: accepted (2026-12-01). Decisions are recorded in
[ADR 0029](adr/0029-yard-designer-stack-and-budgets.md). The build order is in
[YARD_DESIGNER_PLAN.md](YARD_DESIGNER_PLAN.md).

Yard Designer is the homeowner track's design surface: a game-like 3D editor where a
non-technical homeowner reshapes a **sloped** backyard, places things, plants, paints the
ground, compares options and gets ideas. It sits on the slopepack engine, so every number
it shows is still traceable to measured terrain with a stated uncertainty.

> One sentence: **Sims build mode for your real, sloped backyard, where every number is true.**

---

## 0. Agent operating contract

Read this section before any code change.

1. **Reading order.** `CLAUDE.md` → this spec → ADR 0029 → `YARD_DESIGNER_UI.md` → `YARD_DESIGNER_PLAN.md` →
   the ADRs this spec cites (0015, 0016, 0021–0028). `docs/SPEC.md` and `docs/STUDIO_V0.md`
   still govern the contractor path. Yard Designer must not break it.
2. **The engine is the only source of authoritative numbers.** The browser may compute a
   *preview* value for instant feedback (§6.4). Every preview is labelled as one and is
   replaced by the engine value when it arrives. A preview that differs from the engine
   value by more than its tolerance is a bug, and the parity tests catch it.
3. **One GitHub issue per PR.** Write the test with an exact expected answer first, then the code.
   Each task in the plan names its exact-answer test.
4. **Dependencies.** ADR 0029 pre-approves the libraries in §10. Any other dependency
   needs a new ADR line before it is added.
5. **Frozen boundary.** ADR 0029 unfreezes named modules on a schedule. A phase that moves
   a module out of `FROZEN` edits `tests/test_frozen_boundary.py` in the same PR and names ADR 0029.
6. **Status vocabulary is unchanged.** Values are `measured | user-confirmed | inferred | designed`.
   Checks return `pass | fail | unknown`. A rule with `status: placeholder` never produces `pass`.
7. **When reality differs from this spec** (a library API, a size, a browser limit), stop
   and write it down in the PR and in `docs/adr/`. Do not work around it silently.

---

## 1. Goals and non-goals

### Goals

- **G1 Recognise.** Within 3 s of opening a project, the homeowner sees their own yard in
  3D: terrain, house, trees, parcel line, and sun and shadow for today.
- **G2 Play.** They can reshape the ground (terraces, walls, steps, paths, berms), build
  (deck, pergola, fence, fire pit, planters, seating), plant (species with growth over the
  years), and paint surfaces (lawn, mulch, gravel, pavers). The interaction is drag,
  ghost, snap and commit, with unlimited undo.
- **G3 Truth.** Every edit shows live "truth chips": slope %, cut/fill m³ with a low/high range,
  wall height, and rule status. Each value carries its provenance badge.
- **G4 Ideas.** Starter layouts, A/B/C options, a compare view, chat-to-edit, time
  sliders (hour, month, years of growth) and a "Make it real" photoreal impression.
- **G5 Smooth everywhere.** Smooth on a laptop, and smooth on a mid-range phone for viewing
  and light editing (§9).
- **G6 Hand-off.** Export to the existing pack (PDF, DXF, GLB) for a contractor.

### Non-goals for this spec

- Structural engineering. Walls over the rule-pack screen show "needs a professional".
  The app never sizes footings or rebar.
- Hosting and multi-user. Studio stays a local loopback service (ADR 0015 service). Phone
  use goes through the packaged viewer build (§9.4). Remote hosting is a later decision.
- Free-form vertex sculpting as a measured tool. The concept brush (§5.3) is explicitly
  labelled `concept` and never feeds a check.

---

## 2. Experience

### 2.1 Core loop

```
   open yard ──► look around (sun, slope heat-map) ──► pick a verb ──► drag ghost
       ▲                                                      │
       │                                                      ▼
   compare A/B/C ◄── save as option ◄── read truth chips ◄── commit (pop + sound)
       │
       └──► "Make it real" impression  ──►  export pack for contractor
```

### 2.2 Six verbs (the tool palette)

| Verb | What it does | Main objects |
| --- | --- | --- |
| **Shape** | Grading stamps on the design ground | terrace/pad, retaining wall, steps, path, berm/swale, concept brush |
| **Build** | Place parametric structures | deck, pergola, fence, fire pit, planter box, bench, shed pad, play area |
| **Plant** | Place species from a catalogue | trees, shrubs, perennials, hedges (as a line), lawn |
| **Paint** | Paint ground material | lawn, mulch, gravel, pavers, flagstone, bare soil |
| **Light** | Sun and time | hour, month, sun-hours heat-map, shadow study |
| **Compare** | Options and sharing | A/B/C tabs, side-by-side, Make it real, export |

### 2.3 Screen layout: desktop (first release)

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ ◀ Projects   123 Example St ▾     [A]  B   C   + option        ↶ ↷  ⋯  Export │
├───────┬──────────────────────────────────────────────────────────┬───────────┤
│ SHAPE │                                                          │ Selected: │
│ BUILD │                                                          │ Terrace B │
│ PLANT │                 3D VIEWPORT (yard)                       │ ───────── │
│ PAINT │                                                          │ level  ▸  │
│ LIGHT │       ┌─truth chip──────────────────────┐                │ 1092.40 m │
│COMPARE│       │ Terrace B  slope 2.0%  [designed]│                │ size 6×4m │
│       │       │ cut 3.6 m³ (3.1–4.1) fill 3.6 m³ │                │ edge: wall│
│       │       │ wall 0.9 m  ● pass  (≤1.2 m)     │                │ ───────── │
│       │       └─────────────────────────────────┘                │ checks    │
│       │                                                          │ ● 3 pass  │
│       │  [Orbit][Plan][Walk]      ☀ 14:00 ─────●──── Jul ▾        │ ◐ 1 unk.  │
├───────┴──────────────────────────────────────────────────────────┴───────────┤
│ Catalogue drawer: [deck] [pergola] [fence] [fire pit] [planter] [bench] ...   │
│ History: ●──●──●──●──◉ (scrub to undo)                         Chat: "…"  ⏎   │
└──────────────────────────────────────────────────────────────────────────────┘
```

### 2.4 Screen layout: phone (view and light edit)

```
┌───────────────────────┐
│ ◀  A  B  C       ⋯    │
│                       │
│      3D VIEWPORT      │
│                       │
│  ┌ chip ───────────┐  │
│  │ Deck 0.6 m ● ok │  │
│  └─────────────────┘  │
│ ☀ 14:00 ───●──── Jul  │
├───────────────────────┤
│ ▢Shape ▢Build ▢Plant  │  ← thumb zone; long-press = radial menu
│ ▢Paint ▢Light ▢More   │
└───────────────────────┘
```

### 2.5 What makes it feel like a game (requirements, not polish)

- **R-GF1 Ghost, then commit.** Dragging from the catalogue shows a translucent ghost
  that snaps to the terrain, the 0.25 m house-aligned grid (ADR 0024 frame) and nearby
  edges. Its tint is green, amber, red or grey for pass, warning, fail or unknown.
  Releasing commits it as one EditOp.
- **R-GF2 Feedback within 100 ms** (p95, §9). The ghost moves on the next frame. Heavy work
  goes to a Worker, so the UI never waits on it.
- **R-GF3 Juice.** A 180 ms ease-out pop on placement (UI guide §8) and a short "grow-in" for plants.
  Grading shows a soft dust puff and the ground eases to its new level over 250 ms. Each
  verb has one short sound, and a mute toggle is persisted. Idle wind sways plants.
  Everything respects `prefers-reduced-motion`.
- **R-GF4 Few verbs, big targets.** Six verbs. Contextual handles instead of full
  transform gizmos: a ring to rotate, edge arrows to resize, a vertical arrow for height.
  A "Precise" panel for numbers is always one click away.
- **R-GF5 Safe to experiment.** Unlimited undo and redo, and a history scrubber. Options
  are cheap branches. Nothing is lost on reload: the draft autosaves.
- **R-GF6 Never a blank canvas.** A new project offers three starter layouts generated
  for the lot (§7.3).
- **R-GF7 Time is a toy.** The hour, month and years-of-growth sliders update the scene
  live.

---

## 3. Architecture

### 3.1 High level

```
┌─────────────────────────── Browser: Studio (main thread) ──────────────────────────┐
│ Solid 2 HUD: palette · catalogue · inspector · truth chips · options · history · chat│
│        │ dispatch(EditOp[])                               ▲ signals (derived)        │
│        ▼                                                  │                          │
│ ┌──────────────── yard/doc: Design Document (framework-free, pure TS) ────────────┐ │
│ │ Draft v3 mirror · op log · cursor (undo/redo) · branches A/B/C · preview values  │ │
│ │ applyOp() = same semantics as Python (shared JSON fixtures)                      │ │
│ └──────┬───────────────────────────┬──────────────────────────┬──────────────────┘ │
│        │ ops                       │ doc snapshot             │ ops (debounced)     │
│        ▼                           ▼                          ▼                     │
│ ┌ yard/scene: compiler ┐  ┌ yard/interact ────────────┐  ┌ yard/engine: API client ┐ │
│ │ object → mesh builders│  │ camera-controls (3 modes) │  │ POST ops → engine values │ │
│ │ (deck, wall, steps…)  │  │ BVH raycast · snap · ghost│  │ revision + checks        │ │
│ └──────────┬────────────┘  │ handles · freehand · touch│  └────────────┬─────────────┘ │
│            ▼               └─────────────┬─────────────┘               │               │
│ ┌──────────────── yard/render: renderer adapter (three r187, three/webgpu) ─────────┐ │
│ │ WebGPURenderer (auto WebGL2 fallback) · TSL materials via MaterialRegistry         │ │
│ │ terrain = grid + height texture + splat map · InstancedMesh2 plants · near grass   │ │
│ │ SunCalc sun + 1 shadow map · RenderPipeline (GTAO, outline, SMAA) · CSS2D labels   │ │
│ │ on-demand frames · adaptive DPR · quality tiers                                    │ │
│ └────────────────────────────────────────────────────────────────────────────────────┘ │
└───────────┬─────────────────────────────────────────────────────────┬─────────────────┘
            │ postMessage (transferable Float32Array)                  │ lazy fetch
┌───────────▼──── yard/kernel in Workers ───────────┐   ┌──────────────▼── assets ─────────┐
│ existing + design rasters · stamps → design raster│   │ GLB (Meshopt) + KTX2 per category │
│ preview cut/fill (prism) · slope · flow arrows    │   │ assets/manifest.json: licence,    │
│ sun-hours · manifold-3d (lazy) wall/step solids   │   │ sha256, bytes, tier               │
└───────────────────────────────────────────────────┘   └──────────────────────────────────┘
            │ HTTP (loopback, ADR 0015 service)
┌───────────▼──────────────────── Python engine (authoritative) ─────────────────────────┐
│ Draft v3 (pydantic) · design_ops.apply · grading.rasterize_stamps · design.cut_fill     │
│ wall_heights · drainage · rules (calgary.yaml) · checks.json · scene compiler (ADR 0015)│
│ pack: PDF / DXF / GLB · image adapters (Make it real) · LLM adapter (chat → EditOp)     │
└─────────────────────────────────────────────────────────────────────────────────────────┘
```

### 3.2 Responsibilities

| Layer | Owns | Never does |
| --- | --- | --- |
| Python engine | Authoritative geometry in EPSG:2955 doubles, rasters, cut/fill, checks, rules, provenance, exports | Rendering decisions |
| `yard/doc` | The client mirror of Draft v3, the op log, undo/redo, branches, preview values | Touch three.js or the DOM |
| `yard/kernel` | Fast preview maths on rasters in Workers | Report a number as authoritative |
| `yard/scene` | Turn document objects into three.js meshes (procedural builders) | Hold state that is not in the document |
| `yard/render` | Renderer, materials, lights, post-processing, frame loop, quality tiers | Hold design state |
| `yard/interact` | Pointer, touch, camera, raycast, snap, ghost, handles, freehand | Mutate the document except by `dispatch(EditOp[])` |
| `yard/hud` (Solid) | UI state only: panels, drawers, selection | Hold design state |

### 3.3 Source layout

```
viewer/src/yard/
  doc/        document.ts  ops.ts (generated types)  apply.ts  history.ts  branches.ts  preview.ts
  kernel/     raster.ts  stamps.ts  cutfill.ts  slope.ts  flow.ts  sunhours.ts  protocol.ts
  worker/     kernel.worker.ts  solids.worker.ts (manifold, lazy)
  render/     adapter.ts  loop.ts  legacy.ts (temporary, removed in M2-03)  tiers.ts  terrain.ts  materials/registry.ts  materials/stylized.ts
              materials/realistic.ts  vegetation.ts  grass.ts  sun.ts  post.ts  labels.ts
  scene/      compile.ts  builders/{deck,pergola,fence,firepit,planter,bench,wall,steps,path,terrace}.ts
  interact/   camera.ts  raycast.ts  snap.ts  ghost.ts  handles.ts  freehand.ts  gestures.ts
  catalog/    kinds.ts  species.ts  assets.ts
  engine/     client.ts  sync.ts
  hud/        App.tsx  Palette.tsx  Catalogue.tsx  Inspector.tsx  TruthChip.tsx  Options.tsx
              History.tsx  TimeBar.tsx  Chat.tsx
  audio/      sfx.ts
schema/design_ops.schema.json      (single source; generates TS types and pydantic models)
src/slopepack/design_ops.py        (apply, validate; the hand-edit op log)
src/slopepack/editops.py           (exists, P4: chat replies per ADR 0025; compiled to design ops)
src/slopepack/grading.py           (stamps → design raster, in doubles)
src/slopepack/studio/design.py     (Draft v3, migration v1/v2 → v3)
src/slopepack/sun.py               (reference sun position for parity tests)
tests/fixtures/yard/               (shared golden fixtures: ops, rasters, expected outputs)
```

`viewer/src/studio/*` keeps working. Yard Designer becomes the **Design** workspace inside
Studio. The P1–P4 viewer code (`scene3d.ts`, `massing.ts`, `objects3d.ts`, `drawing.ts`,
`selection.ts`, `object-panel.ts`, `chat-panel.ts`, `option-cards.ts`, `summary-text.ts`) is
ported into `yard/*` and then deleted, not duplicated. On the Python side `objects.py`,
`object_checks.py`, `object_edits.py`, `option_summary.py` and `editops.py` stay and are
extended. The plan's baseline table maps each one to the task that moves it.

---

## 4. Data model

### 4.1 Draft v3

Draft v2 (ADR 0023, built in P2) already has `objects`. v3 adds the rest, and `version`
changes from `2` to `3`. A v2 draft migrates with its objects unchanged and `stamps: []`,
`paint: null`, `plants: []`, `brushes: []`. A v3 draft stored before M3-11a gains `brushes: []` and, once, the default `edges` and `batter_ratio` of each terrace stamp. A v1 draft goes through the existing v1 → v2 migration first.
P2 `planting` objects stay objects: they are planting beds (an area with soil, counted in
ADR 0028's soil to add). `plants` holds individual plants with a species, and a plant may
name the bed it sits in with `bed_id` (ADR 0029 D2).

```
Draft v3
├─ version: 3, units: "m", crs: "EPSG:2955", vertical_datum: "CGVD2013"
├─ features[]        (v1: terrace | wall | keep; unchanged)
├─ stamps[]          grading primitives (§5)                       status: designed
├─ brushes[]         concept-brush strokes, one per entry (§5.1)    status: designed
├─ objects[]         structures (§6.2)                               status: designed
├─ plants[]          species instances (§6.3)                        status: designed
├─ paint             class raster: {raster_sha256, classes[], cell_m, runs[]} (§6.5)
├─ options           { A: <name>, B: <name>, C: <name> }   (tags on items, ADR 0029 D10)
└─ tombstones[]      ids that were removed and are never reused (ADR 0029 D15)
   (provenance is a record on each item, not a shared list)
```

Every geometric field is stored in EPSG:2955 doubles. The browser converts to float32 at
the render boundary only, relative to the pack origin (ADR 0005, ADR 0016).

### 4.2 Two rasters

| Raster | Source | Status | Notes |
| --- | --- | --- | --- |
| `existing` | Accepted ground (pack terrain) | measured / inferred per cell | Read-only. Never edited. |
| `design` | `existing` plus stamps, rasterized | designed (edited cells) / inherited | Recomputed from stamps. Never stored as the only truth. |

The stamps are the truth and the design raster is derived from them. The engine
rasterizes in doubles (`grading.py`). The kernel rasterizes the same stamps in a Worker
for preview, and a parity test bounds the difference (§6.4).

### 4.3 DesignOp

There is one closed schema, `schema/design_ops.schema.json`, for every change to a draft.
The P4 chat replies (`editops.py`: `add_object`, `move_object`, `resize_object`,
`remove_object`, `ask_rule`, `clarify`) stay exactly as ADR 0025 defines them and are
compiled into design ops after validation. Hand edits, chat edits and template generation all produce the same ops.

```jsonc
// Common envelope (ADR 0029 D14: ids are 32 hex, minted by the client)
{ "op": "add" | "update" | "remove" | "set_option" | "paint" | "batch",
  "op_id": "<32 hex>", "at": "YYYY-MM-DD", "note": "…",   // note becomes provenance.method
  "id": "<32 hex>",
  "origin": "hand" | "chat" | "template" | "migration",
  "values": { "<param>": { "v": 1092.4, "src": "user" | "default" | "engine" | "text",
                            "text": "…" } } }   // text = original user words for chat (ADR 0025)
```

| op | Targets | Notes |
| --- | --- | --- |
| `add` | stamp, brush, object, plant | Must carry kind and geometry. Defaults are labelled `default` and written into the item. A terrace update that changes the outline's edge count must carry `edges` in the same op. |
| `update` | any id | Partial values. Relative deltas use `delta_*` and are summed by the engine (ADR 0025). |
| `remove` | any id | Leaves a tombstone so undo restores the same id. |
| `paint` | paint raster | Brush stroke: polyline, radius, class. Stored as a stroke so it can be replayed. |
| `set_option` | options | Create, rename, copy A→B or delete an option slot (ADR 0029 D10). |
| `batch` | many | Atomic. One undo step. |

**Rules.** The schema has `additionalProperties: false` everywhere except two maps (`values` and `id_map`), whose entries are checked. Null is never allowed. Unknown op → reject.
An `add` without geometry → reject. A chat-origin number not grounded per ADR 0025 → reject with
`ungrounded_number`.

### 4.4 Op log and history

- The document is `fold(applyOp, migrate(base), ops[0..cursor])`. Undo moves the cursor.
  Redo moves it forward. A new op after an undo truncates the redo tail, and the history
  panel shows this.
- Options are tags on items (ADR 0029 D10). There is one linear log with one cursor. `set_option` ops create, rename, copy or delete a slot, and the client's `optionView(doc, slot)` shows one option. "Copy A to B" is a `set_option` copy with a new id for every copied item.
- Snapshots are taken every 50 ops, so applying the log is O(50) at worst.
- The server stores the log with the draft (`design/oplog.jsonl`) and a revision number.
  The client sends `expected_revision`. A conflict returns 409 with the current revision,
  and the client re-bases (ADR 0017 revision rules).

**Ops endpoint (built, ADR 0030).** `POST /projects/<id>/design/ops` carries `expected_revision`.

- A stale write returns 409 `{code: "stale_revision", current: <n>}` (ADR 0029 D12). A 409 `busy` is a different code and is retried without a rebase.
- It runs **no checks** (D11). The response has `checks.status` `stale` and `engine_values: {}`; the Recalculate job runs the engine.
- Undo and redo post `base_cursor`: the server log is cut to it, then the new ops are appended. The server log has no redo tail; redo lives in the client `History`.
- An accepted post that changes the log is revision + 1, however many ops it holds, and a `batch` applies all or none. An op whose `op_id` is already in the log and equal is skipped; the same `op_id` with a different op is refused `id_reused`.
- Origins: `hand` and `template` are open to the client (`template` since M6-03); `chat` only for a batch the server issued for the exact current draft (`.studio/design/issued.json`, M6-04). `checks.status` is `missing` when no check has ever run. A post whose ops are all skipped, without `base_cursor`, leaves the revision unchanged.

---

## 5. Shape: grading on slopes

Slopes are the reason this product exists. Homeowners do not push vertices. They place
**stamps**, which are parametric and explainable, and the engine can check them.

### 5.1 Stamps

| Stamp | Parameters (defaults are `default`, user edits are `user`) | Effect on the design raster |
| --- | --- | --- |
| `terrace` (pad) | polygon (one closed ring, at most 80 edges), `level_m` (absolute CGVD2013), `edges`: a text with one letter per outline edge (`w` retaining wall, `b` batter; default all `w`), `batter_ratio` (H:V, default 3:1, above 0 and at most 100) | Cells inside → level. Outside, a batter daylights to existing ground. Wall edges make a vertical step and create a `wall` object. Defaults are written into the stamp when the op is applied, labelled `default`; they are never filled in on read. |
| `wall` | polyline, `top_m`, `face: "left" \| "right"`, `material` | Retained side at top. Splits cells. Produces a solid via manifold. |
| `steps` | path polyline (start → end), `riser_m` 0.17, `tread_m` 0.30, `width_m` 1.2, `landing_every_n` 12 | Generated from the elevation change along the path. Riser count = ceil(Δh / max_riser). Landings are inserted. |
| `path` | polyline, `width_m` 1.0, `max_cross_slope_pct` 2, `max_long_slope_pct` (none), `regrade: bool` | Drapes on the ground. If `regrade`, it cuts or fills a ribbon to the limits and reports where it can't. |
| `berm` / `swale` | polyline, `height_m` (± for swale), `width_m` | Sweeps a cosine profile along the line. |
| `concept_brush` | one stroke per entry, in the draft's own `brushes` list: a line (at most 500 points), `mode` `raise \| lower`, `radius_m` (above 0, at most 20), `strength_m` (above 0, at most 5) | Labelled `concept`. Feeds no check, and the truth chips say so. `smooth` is deferred: the op is refused as `not_implemented` and the UI does not offer it. |

**Built differently (M3).** Draft v3 accepts only a `terrace` stamp with `level_m`; the other stamps exist in the engine (`grading.py`) and the kernel (`kernel/stamps.ts`) but cannot yet be saved in the document (follow-up M3-11a, issue #297). As built: `level_from` and a `wall` stamp with `top_m`/`face` do not exist (wall edges of a terrace are derived); a terrace's edges are one `edges` string; a swale is a `berm` with negative `height_m`; the steps parameter is `max_riser_m` (no default; 0.17 is the placeholder rule `steps.max_riser_m`); `regrade` flattens the ribbon (cross slope 0) and reports stretches over the long-slope limit, it does not cut or fill to it; concept is a stamp `role`, and `concept_brush` is proposed, not built (`docs/verification/yard-m3.md`).

The step and path defaults are **geometry defaults, not rule claims**. Their rule
checks (`steps.max_riser_m` and others) are added to `calgary.yaml` as `placeholder`,
so they return `unknown` until confirmed (ADR 0023 pattern).

Limits (ADR 0029, M3-11a): a draft holds at most 100 `stamps`, and at most 300 `brushes` with
50,000 points in all. Brushes have their own list because a stroke is a picture, not an
engineered shape, and one stroke per entry keeps undo clean. A terrace outline with more than 80
edges is refused ("Simplify the outline") because `edges` cannot name more than 80 edges.

### 5.2 Order of application

Stamps apply in document order (as built, berms add on top of terraces and paths whatever their order, and concept goes last; yard-m3.md decision 5). `terrace` and `path` set heights. `wall` resolves
discontinuities. `berm`/`swale` add on top. `concept_brush` is last. The order is part of
the parity fixtures.

### 5.3 Live outputs per stamp (truth chips)

- Slope % (mean, max) on the stamp, and the cross-slope for a path.
- Cut, fill and net m³, each as value and low–high (the engine's sigma method in `design.cut_fill`).
- Wall height range along its length (`design.wall_heights`) and the rule status against
  `retaining_wall.permit_height_m` (currently `default`: 1.2 m). Over it: amber "needs a permit / professional review".
- Drainage: flow arrows recomputed on the design raster. A red marker shows where flow
  heads toward the foundation zone (the check stays `unknown` while that rule is a placeholder).

### 5.4 Overlays (toggle, in Shape)

- Slope heat-map: classes 0–2, 2–5, 5–10, 10–20, 20–33 and over 33 %.
- Cut/fill map: blue for fill, brown for cut, and white within ±sigma (shown as "no change detectable").
- Contours at an interval of at least 2 × sigma (CLAUDE.md rule).
- Flow arrows.

---

## 6. Build, Plant, Paint

### 6.1 Placement mechanics (shared)

1. Pick from the catalogue → the ghost follows the pointer. The raycast goes through
   `three-mesh-bvh` on the terrain.
2. Snap priority: an existing edge or vertex within 0.3 m, then the house frame grid
   (0.25 m, 15° rotation), then free placement. Hold Alt (or use a two-finger hold) to
   disable snapping.
3. Ground conformance per kind: `deck` is level, with its top set from the uphill edge
   and legs to the ground. `pergola` posts drop to the ground. `fence` follows the ground,
   stepped or raked. `fire_pit` sits on a levelled pad that creates an implicit `terrace`
   stamp. `planter` is level. `bench` is level, on a pad.
4. Rule tint updates on every move from preview values. The commit sends one `add` op.
5. Handles appear on the selected object. A drag emits `update` ops, coalesced to one
   undo step per gesture.

### 6.2 Object kinds

These are the ADR 0023 kinds plus additions. All are procedural: dimensionally truthful,
small in code, and there is no GLB.

| Kind | Key params | Ground rule |
| --- | --- | --- |
| `deck` | polygon, `top_m_above_ground` or `top_level_m`, `rail`, `board_dir_deg`, `material` | Level top. Clearance check (ADR 0014 logic, ported to Python per ADR 0021). |
| `pergola` | polygon, `height_m`, `post_spacing_m` | Posts to ground |
| `fence` | line, `height_m`, `style`, `follow: "step" \| "rake"` | Follows ground |
| `fire_pit` | centre, `diameter_m` | Implicit pad |
| `planter` | polygon, `height_m` | Level |
| `bench`, `table_set`, `bbq`, `lounger` | centre, heading | Asset (GLB) props on an implicit pad. Decorative role (ADR 0015 "visual props"). |
| `shed_pad`, `play_area` | polygon | Implicit terrace |

### 6.3 Plants

- **Species record** (`catalog/species.ts`, data only): name, `mature_height_m`,
  `mature_spread_m`, `years_to_mature`, `sun: full|part|shade`, `zone_min` (hardiness),
  `bloom_months[]`, `seasonal_colour[12]`, `lod_assets[]`, `licence`. The starter
  catalogue has about 40 species that grow in Calgary (zone 4a/4b). The list is `default`
  data with a source column.
- **Growth.** The instance scale is `f(age_years)`, using a smooth-step to mature size.
  The years slider (0, 1, 3, 5, 10, 20) sets age for every plant. The month slider drives
  the colour and leaf-on/leaf-off uniforms.
- **Existing trees** from DSM−DTM (ADR 0022) render as instances with their inferred
  height and status badge. The user can confirm, remove or set the species, which emits ops.
- **Sun fit.** When the sun-hours map exists, each plant shows "gets about 5.5 h sun in
  July (needs full sun ≥6 h)" as a chip. This is `inferred` from the terrain, house and tree
  occluders, not a guarantee.
- **Rendering.** (As built: one `THREE.InstancedMesh` per form, not per species; `@three.ez/instanced-mesh` is installed and unused, ADR 0029 M2-03 note 1 and M4 notes.) First draft: `InstancedMesh2` per species and LOD level, with shadow LOD. Trees
  are baked offline from `ez-tree` presets into GLB LOD0/1/2 and a billboard LOD3.

### 6.4 Preview vs. authoritative values

```
 user drag ─► kernel preview (Worker, <16 ms) ─► chip shows "~3.6 m³" (italic, preview badge)
                 │
 commit op ─► POST /design/ops (checks `stale`) ─► Recalculate job ─► engine value 3.6 m³ (3.1–4.1) [designed] ─► chip solid
```

Tolerances: cut/fill within max(0.05 m³, 1 %); slope within 0.1 percentage points;
wall height within 5 mm. The CI parity suite runs both implementations on
`tests/fixtures/yard/*` and fails beyond these tolerances.

### 6.5 Paint

The paint layer is a class raster at 0.10 m on a global EPSG:2955 lattice, stored in the draft as sorted runs with their SHA-256 (ADR 0029, M5-03 notes; a PNG is an export of the runs, not the truth). Classes are `lawn, mulch, gravel, pavers, flagstone, soil`.
Brush strokes are ops, and the raster is derived from them. The render path uses a splat
map with a TSL blend and triplanar sampling on cells steeper than 20 %. Near-field blade
grass grows only on `lawn` cells within the grass radius (§8.3). Paint affects drainage
only in a later phase (runoff coefficients are out of scope now).

---

## 7. Ideas: options, starters, chat, Make it real

### 7.1 A/B/C options

These are branches of the op log (§4.4). Option create, copy, rename and delete already exist
(P4, `/options`) and keep their API. **Compare** shows two options side by side with the
cameras synced, plus a table of totals. The table starts from the engine option summary
(ADR 0028: soil to add as a range, usable area, check counts) and adds cut, fill, wall
length and maximum height, wall face area, and steps. Every row is an engine value; the
viewer only formats it.

### 7.2 Time

There are three sliders: hour (sunrise to sunset), month, and years of growth. Changing
them updates the uniforms only, and the frame cost stays the same.

### 7.3 Starter layouts

A deterministic generator (Python, `starters.py`) produces three layouts from the lot:
"Level patio by the house", "Terraced garden" and "Low-maintenance". It uses the slope
classes, the house back door (if known; otherwise the house edge facing the yard), the sun
map and the parcel. Its output is a list of `template`-origin ops. The same seed gives the
same ops. Starters are ideas and are labelled as such.

### 7.4 Chat → design ops

Chat exists since P4 and follows ADR 0025 exactly: Anthropic Sonnet through the `anthropic`
SDK, key from `ANTHROPIC_API_KEY`, typed replies in `editops.py`, grounded numbers only,
recorded fixtures in tests. Yard Designer changes two things. First, validated chat replies
are compiled into design ops, so they share undo, branches and the history scrubber. Second,
the returned ops show as a **pending diff**: a ghosted preview with accept and reject.
Accepted ops enter the log with `origin: "chat"`. New object kinds and stamps are added to
the chat schema only when their checks exist.

### 7.5 Make it real (photoreal impression)

- The browser will render the depth, object-ID, clay and colour passes from the current camera
  (M7-02: `render_three.py` stays frozen, because it needs Playwright and a scene manifest that
  Studio does not build). The server stores them with `render_controls.save_controls`, the same
  canonical pass format, and hashes each one.
- An image adapter sends the passes and a per-region prompt built from the object kinds
  and materials. The default is fal FLUX depth control. The existing OpenAI and Gemini
  adapters are alternatives.
- The result is always watermarked **"AI impression — not to scale"**. It is stored with
  its inputs' hashes, it never feeds a number, and it costs at most one call per click,
  with a per-project budget shown before the call. The record binds the camera, the design
  revision and every pass by sha256, and its role is `illustrative`. A request that the budget
  cannot pay is refused before any network use.

---

## 8. Rendering

### 8.1 Renderer

- Use `three@0.187.x` via `three/webgpu`: `WebGPURenderer`, which falls back to WebGL 2
  automatically. `?renderer=webgl` forces the fallback, for tests and support.
- All custom shading is TSL. No `ShaderMaterial` and no `onBeforeCompile`.
- Post-processing uses `RenderPipeline`: GTAO at half resolution, outline (selection and
  hover), and SMAA. TRAA, SSR and DOF are only in the realistic or photo tiers.
- The frame loop is **on demand**. Render when the camera moves, an op applies, a tween
  runs, or wind is visible and the tab is focused. Wind pauses after 10 s idle.
- The bake-off gate (plan M0) can switch the backend default to `WebGLRenderer` with GLSL
  if WebGPU fails its budget on the test phones. The adapter isolates this choice.

### 8.2 Terrain

- A single parcel-plus-margin mesh: a `PlaneGeometry` grid at the design raster
  resolution (a cap per tier, `terrainCells` 128, 256, 512 for low, medium, high; every vertex is a real source cell), with
  heights from a float texture in the TSL `positionNode`. An edit is a texture
  sub-update, not a geometry rebuild.
- A context skirt of 30 m beyond the parcel from HRDEM at 2 m, darker and desaturated. (Not built: M2-01b, a data-pipeline change.)
- A CPU mirror of heights is kept for the BVH raycast. The BVH is rebuilt in a Worker
  after a stamp commit, and the previous BVH is used until it is ready.

### 8.3 Look: stylized now, realistic later

```
MaterialSpec(kind) ──► registry.get(kind, tier) ──► NodeMaterial
                         │
          tier = "stylized" (default) | "realistic" | "photo" (offline only)
```

| | Stylized (v1) | Realistic (v2) |
| --- | --- | --- |
| Shading | Banded diffuse, palette atlas, vertex AO | PBR `MeshStandardNodeMaterial` |
| Ground | Flat colours with a soft noise per class | ambientCG CC0 sets (KTX2) |
| Sky | Gradient plus a sun disc | Poly Haven HDRI (1k on phones) |
| Plants | Low-poly (Quaternius/Kenney CC0 + ez-tree stylized) | ez-tree realistic presets |
| Grass | Near-field blades ≤ 50k (phone) | Same, denser on laptops |
| Post | GTAO + outline + SMAA | + TRAA, optional SSR on pavers |

The sun rig is shared by both tiers, so shadow studies are identical across tiers.

### 8.4 Sun

- `suncalc` **2.1.4** gives the position (1.9.0 was replaced: about 0.43° typical error against JPL
  Horizons, 2.x about 0.08°). Its angles are in **degrees**, its azimuth is measured **clockwise
  from north**, and its altitude is the **apparent** (refracted) altitude. So no south-to-north
  conversion is needed: `dir = (sin az · cos alt, cos az · cos alt, sin alt)` in (E, N, U), with
  `az` and `alt` converted to radians. Map to three.js with the existing `toThree` axis
  transform only. The sun's stated sigma is `SUN_SIGMA_DEG = 0.1`. Below 10° apparent altitude the
  time bar says shadow lengths are less certain; nothing is lit below the horizon. The Python
  reference (`src/slopepack/sun.py`) offers both geometric and apparent altitude and the
  parity test compares apparent to apparent. Local times use `America/Edmonton` through `Intl`,
  so they follow the runtime's tzdata (Alberta stopped changing clocks in 2026).
- Use one directional light and one shadow map, with an orthographic frustum fitted to the
  parcel bounding box. The map size is set by the quality tier (`TIERS` in
  `viewer/src/yard/render/tiers.ts`: 1024 low, 2048 medium, 4096 high). These numbers are
  provisional until the phone runs exist (ADR 0029 M2-05 notes, M0 gate report); the first draft's
  "2048² on phones" is not what the low tier uses.
- Sun-hours map: a Worker or GPU pass accumulates visibility every 15 minutes from sunrise
  to sunset for a chosen day. Occluders are the terrain, house massing and tree crowns.
  The result is `inferred`.

### 8.5 Labels

`CSS2DRenderer` for truth chips, dimensions and handles. They are accessible, work on both
backends and keep the bundle small. Do not use troika text.

---

## 9. Performance and assets

### 9.1 Budgets (replace the 540 kB three-chunk ceiling)

The two JS budgets are locked (ADR 0029 decision 3 and D8): **308,000 B gzip** for the first 3D
frame set (the Studio entry, its static imports, and the 3D scene chunk with its static
imports), and **200,000 B gzip** per lazy chunk. The manifold WASM has its own budget of 230,000 B
gzip. They live in `viewer/bundle-budget.json` and are checked by
`tests/viewer/test_bundle_budget.py`. The hardware rows below are still proposed: no phone has been
measured, so every phone figure is `unknown`.

| Budget | Phone | Laptop |
| --- | --- | --- |
| Initial JS (gzip) before the first terrain frame | ≤ 308 kB (locked, D8: first-3D-frame set) | same |
| Each lazy chunk (gzip) | ≤ 200 kB, except manifold WASM (its own budget) | same |
| First render (terrain + house, no plants) | ≤ 3 s on throttled 4G | ≤ 1.5 s |
| Assets in the first 10 s | ≤ 3 MB | ≤ 8 MB |
| Draw calls | ≤ 150 | ≤ 400 |
| Triangles on screen | ≤ 300k | ≤ 1.5M |
| Textures | KTX2 only, ≤ 1024² | ≤ 2048² |
| Estimated GPU memory | ≤ 200 MB | ≤ 600 MB |
| Grass blades | ≤ 50k | ≤ 300k |
| Orbit | ≥ 30 fps (pass at 28.5, ADR 0019) | ≥ 60 fps (pass at 57) |
| p95 input → next frame | ≤ 100 ms (orbit, drag ghost, handle drag, paint stroke) | same |
| Stamp commit → preview chips | ≤ 150 ms (phone), ≤ 50 ms (laptop) | |

### 9.2 Quality tiers

`low | medium | high` are chosen at start-up from the backend, `devicePixelRatio`, a
2-second micro-benchmark, and `navigator.deviceMemory` where available. They adapt at
runtime: DPR steps between 1.0 and 1.75 (phone) or 1.0 and 2.0 (laptop) on rolling frame
time, with hysteresis. Each tier sets the shadow map size, GTAO on or off, grass count,
plant LOD bias and terrain resolution.

### 9.3 Assets

- Sources are CC0 only for bundled assets: Kenney, Poly Haven, ambientCG, and Quaternius
  packs whose page says CC0 (QAL packs are excluded). Poly Pizza only when the model is CC0.
- The pipeline is `viewer/scripts/assets/build.mjs`: `gltf-transform optimize --compress meshopt
  --texture-compress ktx2 --texture-size 1024` (one `--size` for the run; no per-tier size). It writes
  `assets/manifest.json` with path, sha256, bytes, triangle count, licence, source URL and
  tier.
- Standalone textures and the sky (no glTF around them) are compressed with the KTX-Software `ktx` CLI, a build-time system tool that the owner has **not yet approved** (ADR 0029, M9-01 notes and the 2026-12-03 table); gltf-transform covers models, and needs `toktx` (also KTX-Software, also not yet approved). The files in `assets/` today are generated placeholders.
- A CI test fails if any asset lacks a licence entry, or if its hash or bytes do not
  match the manifest. ADR 0015 asset hashing applies.
- Loading is lazy per catalogue category, when the drawer first opens.

### 9.4 Phone delivery

Studio is a loopback service on the owner's computer. Phones get the same renderer
through the packaged viewer (`slopepack package` → `index.html` + sidecars), opened as
files or served on the LAN by `slopepack serve --lan` (new, read-only, token in the URL
fragment like ADR 0015). Phone editing of the draft is a later decision. The renderer,
gestures and budgets are built for phones from day one.

### 9.5 Measurement

Extend `scripts/measure_perf.py` and `docs/PERFORMANCE_RUNBOOK.md` with the new budgets,
plus stats-gl and the three.js Inspector in dev builds. CI reports `unknown` for
hardware budgets (the existing rule). Real-device runs are recorded in
`docs/verification/`.

---

## 10. Dependencies (pre-approved by ADR 0029)

| Package | Use | Load |
| --- | --- | --- |
| `three@0.187.x` | Renderer, TSL | Initial |
| `three-mesh-bvh` | Raycast, snap queries | Lazy, right after the first frame (D16) |
| `camera-controls` 3.1.2 | Orbit / plan / walk cameras | Lazy, right after the first frame (D16) |
| `@three.ez/instanced-mesh` | Plants: per-instance culling and LOD | Lazy (Plant) |
| `suncalc` 2.1.4 | Sun position | Initial |
| `manifold-3d` | Wall and step solids (Worker) | Lazy (first wall or steps commit) |
| `@dgreenheck/ez-tree` | **Build time only**: bake the species LODs | Not shipped |
| `@gltf-transform/cli` | **Build time only**: asset pipeline | Not shipped |
| `stats-gl` | Dev and perf builds only | Dev |
| `json-schema-to-typescript`, `datamodel-code-generator` | Codegen from `design_ops.schema.json` | Dev |
| `anthropic` (Python) | Chat (already in use since P4) | Existing |

The Python sun reference for parity tests is a small NOAA solar-position implementation
in `src/slopepack/sun.py`, not a new dependency.

Excluded for now: React/R3F, Threlte, `solid-three`, pmndrs `postprocessing`, troika,
`three-bvh-csg` (manifold covers it).

Spark (`@sparkjsdev/spark` 2.4.0, MIT) was allowed for the M8-02 reality view only (ADR 0029 M8 D17). At
981 kB gzip it does not fit the lazy budget, so it is built as its own page (`viewer/reality.html`)
and is never in a Studio chunk. Its shaders are not TSL.

---

## 11. Accuracy rules specific to Yard Designer

- Every chip value shows a status badge: `M` measured, `C` user-confirmed, `I` inferred,
  `D` designed, `~` preview, `?` unknown, plus a hover or long-press with its provenance.
- Volumes always show value and low–high. Heights show ± sigma.
- Decorative props, concept-brush ground and AI impressions (role `illustrative`, ADR 0026,
  0027) carry the `decorative`, `concept` or `illustrative` role and are excluded from checks and quantities. Exports leave AI impressions out.
- Float32 lives only in the renderer and the kernel previews. Op values, the document and
  the server use doubles. Kernel inputs are relative to the pack origin, so float32 error
  stays below 1 mm over a 200 m extent. A test asserts this.

---

## 12. Accessibility and input

- Pointer Events only, so mouse, pen and touch share one code path.
- Gestures: one finger drags or places, two fingers orbit, pinch zooms, a long-press opens
  the radial menu, and a two-finger tap undoes.
- Keyboard: verbs on 1–6, `Z`/`Shift+Z` for undo and redo, `Esc` cancels a ghost, `R`
  rotates the ghost 15°, arrows nudge 0.25 m, and `P` opens the Precise panel.
- Every truth chip value is also in the inspector as text. Colours are never the only signal:
  each tint also has an icon (✓ ! ✕ ?).
- `tests/studio/test_accessibility.py` is extended for the new workspace.

---

## 13. Acceptance (whole feature)

1. The owner opens their lot and recognises the yard in ≤ 3 s on a laptop.
2. The owner makes two different options with no typed numbers: one with a terrace and
   wall, one with a deck, steps and planting. Every chip value is traceable to the engine.
3. Golden fixtures: the cut/fill preview and engine agree within tolerance, and the
   synthetic exact-answer cases are exact (plan M3).
4. The sun position matches the reference within 0.1° altitude and 0.5° azimuth for the
   test dates.
5. The phone budgets in §9.1 pass on the three test devices, recorded per the runbook.
6. A chat request produces checked ops or a clear refusal, and never an ungrounded number.
7. The export pack contains the option geometry, and DXF/PDF/GLB open and match the
   engine values.

---

## Changes from the first spec

What the built code does differently from the first version of this document. Each line names its
source.

- **Options are tags, not branches.** One linear op log, global undo, `optionView` (§4.1, §4.4; ADR 0029 D10, ADR 0030; PRs #158 to #162).
- **The ops endpoint runs no checks** and returns them `stale` (D11); one project revision with 409 `stale_revision` (D12); the server log has no redo tail (ADR 0030).
- **Ids and ops:** 32-hex ids minted by the client, `op_id`, `origin` and `at` on every op, and an optional `note`; the union is `DesignOp` and `EditOp` stays the chat union (D14; #158). Removed ids go in `tombstones` (D15; #159).
- **No new validator dependency:** a hand-written JSON Schema subset validator in TypeScript (D13; #158).
- **Plant beds stay objects**; `plants` holds individual plants and starts empty (D2).
- **True height scale by default;** exaggeration is a render-only view setting (D3; #277).
- **Paint is stored as runs in the document**, not as a PNG with a sidecar: `{raster_sha256, classes, cell_m: 0.1, runs}` (ADR 0029 M5-03 notes; #189).
- **Stamp parameters as built (M3; engine and kernel only, the document accepts just `terrace` with `level_m` so far):** a terrace's edge types are one `edges` string, one letter per ring edge (`w` wall, `b` batter), not per-edge objects; a swale is a `berm` with negative `height_m`; wall edges of a terrace are derived, never stored; `StepsSpec` defaults are width 1.0 and no landings (the table in §5.1 says 1.2 and 12); steepness overlay has the six classes of §5.4 (UI guide §2.2 has four); level handle step is 0.05 m (`docs/verification/yard-m3.md`; #201 to #209, #259, #266).
- **Sun:** `suncalc` 2.1.4 with degrees, north-based azimuth and apparent altitude; `SUN_SIGMA_DEG = 0.1` (§8.4; ADR 0029 M2-05 notes; #215).
- **Budgets locked:** 308,000 B gzip on the first-3D-frame set, 200,000 B per lazy chunk, manifold WASM 230,000 B (§9.1; ADR 0029 decision 3, D8; #139 introduced the budgets, #150 locked 308,000 B, #263 the WASM).
- **Lazy loading:** `three-mesh-bvh` and `camera-controls` load after the first frame (D16; #211, #293).
- **Renderer scope:** only Studio's 3D scene moved to the WebGPU adapter; the packaged viewer and the golden renderer stay on `WebGLRenderer` (D9). The comparator of the bake-off gate is WebGPURenderer's own WebGL 2 backend (D5). The backend default is not decided: the phone runs are on hold (ADR 0029, 2026-12-03 table).
- **Make it real:** the passes are to be rendered in the browser, not by `render_three` (M7 D17, still awaiting the owner's OK); the server side takes them and browser capture (`passes.ts`) is not built; the AI picture role is `illustrative` (M7 D19); the watermark is drawn in the pixels by `slopepack.watermark`, with no Pillow (M7 D20); default provider `fal-ai/flux-pro/v1/depth`, unchecked against fal (M7 D18; #268).
- **Spark** is allowed as its own page, not a lazy chunk (§10; M8 D17; #286, #298).
- **Years slider** follows the UI guide (Now, 3, 10, 20), not §6.3's steps (`docs/verification/yard-m4.md`; #274).
- **Realistic tier textures** use the KTX-Software `ktx` CLI at build time because `gltf-transform` compresses only textures inside glTF files; that tool is not yet approved by the owner (ADR 0029 M9-01 notes; #284).

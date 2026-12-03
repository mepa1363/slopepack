# Yard Designer M4 (Build and Plant): verification record

Written 2026-12-02 by the M4-finish session. Nothing here is merged by this session; the owner merges.

## Gate: **not met, and cannot be met by these tasks alone**

Spec §13.2 gate: two options built with no typed numbers; 200 plants inside the phone draw-call budget.

| Gate item | Status | Why |
|---|---|---|
| Two options built with no typed numbers | **unknown** | There is no Yard app shell on `main`. Every M4 task is a tested pure model or a view component that is not mounted (catalogue, ghost, handles, sliders, juice). Nothing can be clicked end to end yet. Proposed follow-up: **M4-12, wire the M4 pieces into the shell** (catalogue -> ghost -> commit -> handles -> Precise -> options). |
| 200 plants within the phone draw-call budget | **laptop measured, phone unknown** | 200 plants render in **14 draw calls** (one InstancedMesh per form, plus a trunk mesh for tree forms), counted on the CPU in a test. That is a count, not a frame time. Phone: `unknown` until run on a real phone. |

## Tasks

| Task | PR | State | What |
|---|---|---|---|
| M4-04 (engine) | #193 | merged | Kinds planter, bench, shed_pad, play_area; fence step/rake; implicit pads; placeholder rules always `unknown`. |
| M4-07 | #196 | merged | 41 default species, growth curve. |
| M4-08 | #197 | merged | Plant placement ops (single, hedge, mass). |
| M4-03 | #261 | merged | Deck builder `scene/builders/deck.ts`. |
| M4-02 | #264 | merged | Snap and ghost placement. |
| M4-05 | #265 | open | Handles (rotate, edge, radius, height) and Precise model. |
| M4-10 | #272 | open | Sun-hours worker and plant sun fit. |
| M4-09 | #274 | open | Years and month sliders (uniforms only). |
| M4-11 | #275 | open | Juice, persisted mute, reduced motion. |
| M4-01 | #276 | open | Catalogue drawer, thumbnails, keys 1-6. |
| M4-06 | #279 | open | Asset pipeline and manifest. |

Not built: M4-04 TS builders for fence, pergola, fire pit and the new kinds (need the scene); M4-07b ez-tree bake (needs approved assets and `toktx`); existing-tree confirm/remove/set species.

## Measured (this session)

- Sun hours (M4-10): 400 x 400 cells at 0.25 m takes 20.7 s on a laptop in Node (one core). Phone: `unknown`. Calgary 2026-06-21 day length 16.55 h matches NOAA within the test tolerance.
- Draw calls: 14 for 200 plants (CPU count). Years and month sliders allocate no BufferGeometry (tested).
- Viewer node tests on each open branch pass after merging `main` (375 to 409, depending on branch); `tsc --noEmit`, `ruff format --check .` and the HUD copy, layering, node coverage and bundle budget guards pass. The full strict pytest suite was not run end to end (45+ min); CI is the check.
- Bundle: no new viewer chunk reaches an entry yet (nothing is mounted).

## Assets (approved by the owner 2026-12-03; in PR #279)

The owner downloaded the four Kenney zips by hand (kenney.nl refuses scripted downloads with 403; no workaround was tried). Licence checked from each kit's bundled `License.txt`: all four are CC0 (Furniture Kit 2.0, Nature Kit 2.1, Interface Sounds 1.0, Impact Sounds 1.0).

| Asset | From | Bytes | Use |
|---|---|---|---|
| props/bench | Furniture Kit | 10,756 | bench |
| props/tableRound | Furniture Kit | 6,444 | table set |
| props/chairRounded | Furniture Kit | 17,156 | table set chair |
| props/loungeChairRelax | Furniture Kit | 13,904 | lounger (nearest match) |
| props/campfire_stones | Nature Kit | 17,344 | fire pit |
| sounds/drop_001, pluck_001, confirmation_001 | Interface Sounds | 5,859 / 6,317 / 8,968 | place, plant, shape |
| sounds/impactSoft_heavy_000 | Impact Sounds | 6,570 | build |

Total committed: about 0.1 MB of output (plus the same again as sources under `assets/src/`). sha256 and bytes are in `assets/manifest.json`, checked by `tests/yard/test_assets_manifest.py`. Models are copied as downloaded: no Meshopt or KTX2 pass (no tool was installed; they are 7 to 17 KB each).

Not done: no BBQ exists in the kits (campfire stones used for the fire pit; BBQ stays unbuilt); `@dgreenheck/ez-tree` was not fetched (the bake needs gltf-transform and the KTX tool, which were not approved); Quaternius not used. The meshes are not yet used by any scene code (no shell).

## Open decisions for the owner

1. **Deck reference edge.** The plan reads the floor at the uphill edge; the engine (ADR 0014, `object_checks.py`) reads it at the edge nearest the house. The TS builder uses the engine value when known. Choose one.
2. **KTX2 and `toktx`.** Needs the `toktx` (or `ktx`) binary on a dev machine, and a Basis transcoder WASM budget line in ADR 0029 (not added). No KTX2 texture ships until decided. `@gltf-transform/cli` pulls in `sharp`, which downloads a native binary; the script never installs it.
3. **Asset path.** Spec says `assets/`; the loader reads `yard-assets/`. A strict GET route in `studio/server.py` maps one to the other (not built).
4. **Props that are not kinds** (table set, BBQ, lounger) versus the kinds parity test.
5. **Spec §8.4** describes suncalc azimuth as measured from south; suncalc 2.x measures from north. The code uses north.
6. **Years steps.** Spec says 0/1/3/5/10/20; the UI guide says Now/3/10/20. Built the UI guide.
7. **Bench and implicit pad.** Spec §6.2 gives a bench a pad but §11 excludes decorative props from checks. Built: neither.
8. **Op API** cannot set `follow` or `panel_m` on a fence; choice params in `update` lack validation.
9. **Species data** are working defaults (single heights, no ranges); add a range before any check consumes them. Green ash is flagged.
10. **Mounting.** Approve a follow-up M4-12 to wire the pieces into the shell; it is what the gate needs.

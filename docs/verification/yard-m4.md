# Yard Designer M4 (Build and Plant): verification record

Written 2026-12-02 by the M4 session. Status: **partial**. Only the tasks that do not need M2 were built.
Nothing here is merged; the owner merges.

## Built (PRs open)

| Task | PR | What |
|---|---|---|
| M4-04 (engine side) | #193 | Kinds `planter`, `bench`, `shed_pad`, `play_area`; fence `follow` step/rake and `panel_m`; implicit balanced pads (fire pit, shed pad, play area); planter soil; placeholder rules `fence.max_height_m`, `shed_pad.max_area_m2`, `shed_pad.min_setback_m` (always `unknown` + `indicative`). |
| M4-07 (data and growth) | #196 | `catalog/species.ts` (41 species, all `default` with a note and date), `growth.ts`. |
| M4-08 (placement) | #197, stacked on #196 | `doc/plants.ts`: single, hedge, mass, bed mass, as `add` ops. |

Exact-answer tests, each written first and seen failing:
- Fence on z = 0.2 y, (0,0)->(0,10), step, 2.4 m panels: 5 panels (4 x 2.4 + 0.4), panel top = ground at uphill post + 1.8, max height above ground 2.28 m (float32 DEM, abs 1e-3).
- Shed pad 3 x 2 m over y 4..6: level 1001.0, cut = fill = 0.3 m3. Planter 2 x 1 m, 0.4 m: soil 1.0 m3.
- Growth: scale(years_to_mature) = 1, scale(0) = sapling_fraction, monotone 0-30 y for all 41 species.
- Hedge 10.0 m at 0.75 m: 14 plants, first at 0, last at 9.75 (checked at UTM coordinates and schema-valid). Mass 4 x 3 m at 1/m2: 12. A polygon moved to UTM gives the same count.

Local test state: new Python tests pass (123 in the touched files); `npm test` 174 pass, `tsc --noEmit` clean. The WhiteboxTools binary is not installed in this worktree, so about 114 pipeline tests (golden pack, derive, flow, package) could **not** run locally; CI is the check. `tests/fixtures/golden_pack_numbers.json` was updated by hand for the three new rule values.

## Blocked (not built, not stubbed)

M2 has only its prep PR (#191) open: no scene, terrain BVH, cameras, HUD or `sun.py` exist.

| Task | Blocked by |
|---|---|
| M4-01 catalogue drawer | M2-10 HUD shell, M2-02 `catalog/kinds.ts` and materials |
| M4-02 ghost placement and snapping | M2-01 BVH terrain, M2-04 cameras |
| M4-03 deck port | M2 scene and compile |
| M4-04 TS builders (fence, pergola, fire pit, new kinds) | M2 scene |
| M4-05 handles | M2-04, M2-01, M2-10 |
| M4-06 asset pipeline | **owner decision** (below); the "lazy on first drawer open" test also needs M4-01 |
| M4-07b ez-tree bake | M4-06 |
| M4-09 years and month sliders | M2-03 (`@three.ez/instanced-mesh` is not installed yet) |
| M4-10 sun-hours | M3-01 worker, M2-05 `sun.py`, M2-03 tree crowns |
| M4-11 juice and sounds | M2 loop and HUD |
| M4-08 existing-tree confirm/remove/set species | M2-03 and a decision: P1b trees are not Draft v3 items |

## Measured

- Bundle: not measured; no viewer chunk was added (`species.ts`, `growth.ts`, `plants.ts` are not imported by any entry yet).
- Asset sizes, draw calls, phone numbers: `unknown` (no assets, no scene).

## Open decisions for the owner

1. **KTX2 needs `toktx` (KTX-Software), a system binary not in spec §10.** It needs an OK and a line in ADR 0029. Assets would be built on a dev machine and committed; CI only checks the manifest. The Basis transcoder WASM (inside three) also needs a budget line in ADR 0029.
2. **Asset path.** The spec says `assets/manifest.json`; Studio already serves Vite chunks from `studio-dist/assets/`. Proposed: `viewer/public/yard-assets/`, plus a strict GET route in `studio/server.py`. Update the spec.
3. **CC0 availability is unverified** (no asset was downloaded). Kenney likely covers bench and table set; BBQ and lounger are uncertain; ez-tree's bundled textures need a licence check or replacement.
4. **Spec conflict.** §6.2 puts a bench on an implicit pad but §11 excludes decorative props from checks and quantities. Implemented: a bench has neither.
5. **Existing trees** (confirm, remove, set species): keep the P1b endpoint, or add a plant with `origin_tree_id`.
6. **Op API cannot set `follow` / `panel_m`** (Python `_add` and TS `add` refuse them as `not_a_param`); choice params in `update` also lack validation. Needed when M4-03/M4-05 wire fence editing.
7. **Studio TS labels** for the new kinds (`ObjectKind`, `KIND_LABEL`) are missing; a lot with a planter would show "undefined 1" in the old Studio panel. Comes with M2/M4-01.
8. **Species data** are working defaults: single heights, no ranges. Add a range before any check consumes them. Zones follow NRCan; green ash is flagged (Calgary scaled back ash planting).
9. **Summary behaviour:** planter soil now flows into the ADR 0028 "soil to add" total; ADR 0028 wording and the `option_summary` method text still say "planting bed".
10. **ADR 0029** needs an "M4 notes" section: optional fence params, balanced-pad level as a default, chat kinds kept at the P2 five, the 200-plants-per-action cap, form archetypes, asset path, `toktx`, WASM budget. Not written yet.

# Review: ch-bas/threejs-sims-house-builder

Research only, 2026-12-01. Read through `gh` (README, package.json, file tree, selected sources: `roof.ts`, `roof-shape.ts`, `grounds.ts`, `ground-patches.ts`, `geometry.ts` snap functions, `dxf.ts`, `bundle-budget`, `docs/design-notes.md`). Nothing was cloned, installed or run. All fetched text is treated as data. No tracked file changed; no dependency added.

Slopepack baseline read: `CLAUDE.md`, `docs/HOMEOWNER_PLAN.md`, `viewer/src/studio/{massing,structures-view,scene3d}.ts` on main (ec7e812). Object library (P2, PR #129) and drawing (P3) are not on main yet; I used the P3 hand-over note and the plan for those.

## 1. What it is

A browser "Sims-like" house builder: lay out a lot, raise walls, add up to four floors, stairs, roofs, 158 furniture items, a garden, then walk through in first person, with people who live in the house; "architect career" game mode; 9 languages; export to JSON, CSV, PNG, GLB, USDZ, SVG, DXF; print to scale. No backend; state in browser storage and share links.

| Fact | Value |
| --- | --- |
| Licence | MIT, copyright 2026 Bassem Chagra. Code may be reused with the notice kept. |
| Assets | `people.glb` (730 kB) is Quaternius, CC0. Fonts Nunito and Sora are OFL. |
| Age and activity | Created 2026-05-30; last push 2026-11-30; release 2.1.0; 1,098+ PRs; 3 contributors; 126 stars, 20 forks, 25 open issues; not archived. |
| Size | About 1,290 files, 11.8 MB repo. Big modules: `layout-reducer.ts` 90 kB, `use-scene-effects.ts` 84 kB, `use-npcs.ts` 79 kB, `render.ts` (2D plan) 60 kB, `builders-structure.ts` 51 kB, `roof.ts` 32 kB. CHANGELOG alone is 167 kB. |
| Stack | Next.js 15 (static export), React 18, Zustand, Tailwind, raw three.js `^0.187` (we pin 0.170.0), TypeScript 6, Vitest. No other runtime 3D libraries. |
| Own bundle budget | Gzip: first load 783 kB, largest chunk 350 kB. Our three.js chunk is 532.5 kB against 540 kB (check that the units match before comparing; theirs is stated as gzip). |
| Quality signals | Strict TS, many co-located tests, CI, a post-build bundle check, a CSP script, a service worker, an `a11y`-minded README. Very active, mostly single-author. Maturity is high for a hobby project but it is a fast-moving game, not a library: no published package, no API stability. |

## 2. How it is built (relevant parts)

- **Pure `lib/` plus three `three/` builders.** Geometry rules are pure TS modules (`roof-shape.ts`, `grounds.ts`, `geometry.ts`, `footprint.ts`, `stairs.ts`, `floor-holes.ts`, `plan-export/*`) and mesh builders take the three runtime as a parameter (`typeof import('./three-runtime')`), so webpack can split three out. The builders are the only code that touches meshes.
- **Walls, floors.** Walls are exterior and drawn interior partitions with openings cut through; floors have per-room patterns; up to 4 floors with their own heights; rectangular or L-shaped footprint (`footprint.ts` cutout).
- **Roofs.** Four styles: none, flat, gable, hipped. Pitch multiplier 0.5 to 1.6, ridge axis choice, 0.35 m eave overhang, dormers, L-roof. Procedural shingle texture cache (LRU). `roof-shape.ts` is a pure module read by the builder, dormers, GLB export and camera framing.
- **Doors, windows.** Wall-mounted items that cut the wall; door swing arcs; snapped to the wall face.
- **Placement and snapping.** `snapToGrid`, `snapToWall` (flush to nearest wall face within a threshold, partition faces too), `snapToNeighbors` (edges and centres), keep-out rectangles, collision reasons, auto-organize. Drag handlers with a drag plane, ghost preview for catalogue placement, a release lands as one undo entry, an aborted drag restores with no entry.
- **Garden.** `grounds.ts`: rectangles of paving, gravel, timber deck or lawn on the lot, validated and clipped against the building, steps and other patches. `ground-patches.ts`: one merged mesh per kind, slabs that follow a sloped site.
- **Undo/redo.** Snapshot-based on the whole layout in a reducer; every action reversible with no per-action code. A restore-point ring plus backups.
- **Save/load.** JSON in browser storage with a versioned, non-destructive schema migration; share links; backups with add or replace.
- **Export.** Hand-rolled DXF (no dependency): metres 1:1 (`$INSUNITS=6`), AC1015, layers, verified with ezdxf. SVG plan, GLB, USDZ.
- **Terrain.** A parametric `TerrainSpec` slope for the lot, not measured data. Units are metres, local origin at the room corner; no CRS, no datum, no uncertainty fields anywhere.

## 3. Comparison with the homeowner track

| Slopepack need | Their equivalent | Verdict |
| --- | --- | --- |
| House massing from estimated heights (`massing.ts`, hatched, value ± sigma, schematic roof block) | Full parametric building (walls, storeys, roofs, dormers) from user-typed dimensions | Different goal. They model what the user designs; we show what the DSM says with sigma. Their roof is exactly what we must not claim (a shape we do not know). Idea only. |
| Object library: deck, pergola, fire pit, planting bed, fence | Garden patches (deck, paving, gravel, lawn), fences round the lot, pool, pond, 158 items built by parametric builders | Closest match. Their clipping and validation rules for ground patches and their slab-follows-slope approach are the useful part. Their fixed numbers (heights, overhangs) are game defaults with no provenance. |
| Freehand drawing (raycast, simplify, close, square, snap, correction report) | Click-drag rectangles on a 2D plan; no freehand | Nothing to take. |
| Drag placement | Mature: drag plane, ghost, snap to wall, snap to neighbours, keep-out, collision reasons, one undo entry per gesture, abort on lost pointer capture | Good source of behaviour to compare against (borrow ideas). |
| Undo | Whole-layout snapshots | Fits our small `objects` array; a plain copy-on-edit stack would do. |
| Save/load | Versioned local JSON | We already have server-side projects (`project.lock`, schema migrations). Not needed. |
| DXF | Local-origin, metres, no georeference | Ours is georeferenced via ezdxf. Not needed. |
| Phone | Docked touch HUD, bottom sheet, thumb stick | Idea only. |

## 4. Fit against slopepack's rules

- **Provenance and uncertainty on every number.** Nothing in the project carries provenance, `sigma_v_m` or a status. Every dimension is a design value. Any code taken must have its numbers wrapped (as our P2 objects already are `designed` with a source). Fails the rule by default.
- **No false precision.** Their roofs, eaves and storey heights are exact. Importing their house modelling would reintroduce the claim we deliberately avoid (ADR 0022: p25 is not the eave; roof shape is schematic).
- **Metric, projected CRS.** Metric yes; local origin, no CRS. Compatible with our "float32 relative to a local origin" viewer rule. No conflict, no help.
- **Phone performance and the 540 kB chunk ceiling.** Their code is React and Next; it cannot be dropped into our Solid and Vite studio. A direct port of a module is feasible only for pure `lib/` files, which add little to the three.js chunk if they do not import three. Any builder that imports three adds to the chunk, which has 7.5 kB of headroom. Their GLB people model is 730 kB: out of scope under our "no GLTF assets" decision.
- **Dependencies.** Reusing pure TS adds none. Adopting their stack would add React, Next, Zustand and Tailwind: refused.

## 5. Ranked shortlist

Ranked by value for the homeowner track against risk. Nothing here is adopted; each is a proposal.

1. **Borrow an idea: ground-patch validation rules (`grounds.ts`).** One pure module that clips a drawn rectangle against the building, steps and other patches, keeping the largest remaining part, with a minimum size and a cap on count (`MAX_GROUNDS = 32`). For P2/P3, apply the same idea to drawn objects: clip against the house footprint, the parcel and other objects, and return a correction report line for anything changed (ties to the P3 correction report). Re-implement in Python (the engine is the source of numbers) or as a small TS helper. Licence MIT, so a port with a notice is allowed, but we would re-derive it, not copy. Dependency: none. Bundle: about 0 kB (pure, no three import). Accuracy risk: low if the clip is done in the engine with a stated tolerance; performance risk: none.
2. **Borrow an idea: placement and snap behaviour (`drag-handlers.ts`, `snapToWall`, `snapToNeighbors`, `collisionReason`).** For drag placement: snap flush to a house face or fence line, snap to neighbouring objects' edges, show a text reason when a placement is rejected (`collisionReason`), one undo entry per gesture, abort restores state on lost pointer capture. Adopt the behaviours; write our own small functions in `viewer/src/studio/`. MIT, no dependency. Bundle: about 1 to 3 kB if pure and kept out of the three chunk. Accuracy risk: snapping moves values, so the snapped position must be recorded as `designed`, with the snap tolerance named and shown (no silent change). Performance: low.
3. **Borrow an idea: roof pitch and ridge parameters (`roof-shape.ts`) as an optional, user-confirmed "roof type" field.** Only after the owner confirms a roof style; until then the schematic block stays. The module is a clean model: style, pitch multiplier clamped to a range, ridge axis defaulting to the longer side. Do not take the numbers (0.35 m overhang, 0.2 m flat slab): they are game defaults with no source. MIT. Dependency none; bundle adds a few kB if the mesh is built (chunk headroom is 7.5 kB, so tight). Accuracy risk: high if shown as a measured shape; keep `user-confirmed` or `designed` and label it. Defer past P2.
4. **Borrow an idea: slab that follows terrain (`ground-patches.ts`).** For decks and planting beds on a slope: build one merged mesh per kind with the top sampled from our real DTM (via `relativeHeightAt`) instead of a parametric slope, with a small z-fight offset per kind. The principle matches what P2 needs for a deck over sloping ground and for clearance checks. Dependency none; bundle: small, reuses existing geometry. Accuracy risk: the drawn slab must show the same ground the check uses; performance: merged meshes are cheap on phones.
5. **Borrow an idea: bundle budget gate.** They have a post-build `check:bundle` script with a budget file, a headroom factor, and "raising a budget is a review decision". We already have a 540 kB ceiling; a small script that fails the build and prints the biggest chunk files would make the ceiling enforceable, and the 7.5 kB of headroom visible. Not three.js related. MIT; no dependency (plain Node). Bundle: none. Risk: none.
6. **Borrow an idea: DXF layer discipline.** Their DXF export has named layers, closed LWPOLYLINEs for footprints, and an audit check with ezdxf. Our DXF already exists and uses ezdxf; the only useful note is a CI audit step (`doc.audit()` with zero errors) if we do not have one. Low value; ignore unless P2 objects go into the DXF.
7. **Ignore: walkthrough, people, NPCs, lighting and weather, career game, i18n, USDZ/AR, plan renderer.** Large, game-specific, and several (people.glb 730 kB, shadows, weather) break the phone and chunk limits. No accuracy value.
8. **Ignore: whole-app adoption or forking.** React/Next/Zustand/Tailwind stack, no provenance model, no CRS, parametric terrain only. A fork would need every number re-wrapped and a different framework; cost far exceeds benefit.

## 6. Notes and caveats

- MIT permits reuse of code with the copyright and licence notice kept. If any code is ported, record it in `docs/` and the file header; a derived module needs the notice. Re-implementing a documented idea needs no notice.
- Their three.js version (0.187) is newer than ours (0.170.0); no API from it should be assumed available. Check any snippet against 0.170 before use.
- I did not run or build their code, so I cannot say what their real bundle size or frame rate are. The budget file values (783 kB first load, 350 kB largest chunk, gzip) come from their repo, not from a build.
- Two things worth a decision from the owner, none urgent: whether a "roof style" field should exist at all (item 3), and whether snap tolerances should be user-visible numbers (item 2).

# Homeowner track: phased plan

Decided 2026-11-30 by the owner (first user, a homeowner). Reasons are in ADR [0021](adr/0021-homeowner-track-and-unfrozen-scope.md) to [0027](adr/0027-photo-and-scan-reconstruction-boundary.md). Gates are in [MVP.md](MVP.md#homeowner-track-owner-decision-2026-11-30). Rule: the engine is the only source of numbers.

## Phases

| Phase | Content | Acceptance |
| --- | --- | --- |
| P0 Decisions | ADRs 0021 to 0027, frozen-boundary test, doc updates. No product code. | Docs and the boundary test are in main. |
| P1 Backyard in 3D (P1a backend and P1b viewer built, branch `homeowner/p1b-viewer`, PR pending) | House massing and tree candidates from DSM minus DTM (ADR 0022). Change `acquire_surfaces` so a non-HRDEM ground can take heights. Fences: the source is not confirmed (the City data may not have fences; check before P1 starts, else the user draws them). Drawn in code. | The owner recognises their yard. Heights are `inferred` with sigma. First render stays within the T12 budget. |
| P2 Object library (built, branch `homeowner/p2-objects`, PR pending) | `objects` schema and migration (ADR 0023), parametric deck, pergola, fire pit, planting and fence, deck clearance in Python checks. Placeholder rules stay `unknown`. | Two alternatives made with no typed numbers; every value traceable. |
| P3 Freehand drawing | Raycast, simplify, close, square, snap, with a correction report (ADR 0024). Ink interaction re-implemented in Studio. | Same as P2 for drawn shapes. |
| P4 Options and chat | Up to three checked options A/B/C. Chat text to typed `EditOp` (ADR 0025), recorded fixtures only. | Same as P2 for chat-made edits; ungrounded numbers rejected. |
| P5 Photo overlay | Camera module with `project_to_pixel`, EXIF intrinsics, 6 or 7 parameter pose (ADR 0026). | Held-out error 10 px or less on the owner's photos, else `unknown`. |
| P6 Spikes | Phone LiDAR scan: a field trial of the existing metric-scan path (ADR 0012, Studio J3, 4-parameter fit), so it is product work under Gate 2 rules. Photogrammetry as an illustrative layer (ADR 0027): a spike only. | LiDAR: Gate 2 residuals on the owner's lot. Photogrammetry: a written finding, no product path without owner approval. |

## Ordering

P0, then P1. P2 needs P1. P3 and P4 each need P2 and can run in either order; chat (P4) is the part that needs a provider decision, so do drawing first if the provider is still open. P5 needs P1 (a model to match). P6 can start any time after P1 and blocks nothing.

One GitHub issue per PR. The test with an exact answer comes first.

## Open decisions

1. **LLM provider for chat (P4).** Not chosen. No code, dependency or secret exists. The data that would be sent is fixed in ADR 0025. A key would come from an environment variable only. Decide before P4 starts.
2. **Deck, pergola and fire-pit rules.** Setback, rail height, maximum height and clearances are PLACEHOLDER. They need the owner's confirmation, and a citation, date and reviewer, before they can show anything but `unknown`.
3. **Phone performance headroom.** The three.js chunk is 526 kB against a 540 kB ceiling. So visuals are drawn in code and instanced, with no GLTF assets. If a phase needs more, raise the ceiling as a recorded decision, not silently.
4. **Tree candidate rule.** On the owner's lot, 667 of 927 paired cells outside the footprint are above 2 m. That is a count of cells, not of trees. A threshold alone is far too coarse, so P1 finds local maxima, tunes the rule and lets the user confirm or remove candidates.
5. **Edge-mixing term for heights.** ADR 0022 gives sigma as sqrt(2) times the bundle accuracy plus an edge term. The term and the source of the accuracy figure (null in the spike bundle) are set in P1.
6. **Stale heights.** The federal data is from 2020 and the City terrain from 2022 to 2024. P1 decides how to flag a likely change.

## Status

- **P2 (object library): built on branch `homeowner/p2-objects`, PR pending.** All five objects (deck, pergola, fire pit, planting, fence), placed by clicking and dragging the 3D yard with no typed numbers; every dimension is a named constant marked `default` (`src/slopepack/objects.py`). Draft version 2 with a version 1 migration and a loud refusal the other way; the `objects` layer in `options.gpkg`; engine values with provenance and sigma; Python checks (inside the lot, clear of the house, ground under it, deck clearance from ADR 0014, soil to add for a planting bed); the five placeholder rules in the rule pack, always `unknown` with an `indicative` result; Studio endpoints to add, move, turn and delete (revision-checked, one transaction with the checks). Details are in [SPEC.md](SPEC.md#homeowner-track-additions-p1a-p1b-and-p2-built-the-rest-planned). Same branch, from the owner: confirm or remove a tree candidate, demote neighbours' trees, stop tree-label collisions, a disabled Fences toggle that points to the Fence tool, a clear DEM-path error. Three.js chunk 532.57 kB against 540 kB. **Open for the owner:** the five placeholder values are working numbers, not City values; whether a deck's soil to add should mean something (a deck is on posts, so it is not applicable here); the object edit runs the whole check and preview (about 7 s on the fixture), so there is no live preview of the result while it runs. Not built: objects in the PDF, DXF or delivery pack; undo of an object edit from the Design buttons works through the draft history, but the checks then need Check drawing.

- **P1b (viewer): built on branch `homeowner/p1b-viewer`, PR pending.** `massing.ts` draws the house (schematic roof, no claim of shape), instanced tree candidates and the fence code path, in code only, with House, Trees and Fences toggles. Estimates are hatched and labelled with value ± sigma and the acquisition date; `stale` and the pack's note show beside them; unknown structures draw the outline and the reason only. A "confirm your eave height" field stores a `user-confirmed` eave (sigma 0.1 m, assumed) through `PUT /projects/<id>/eave`. The new-project form is one address box with **Find my yard**. Three.js chunk: 532.56 kB (was 526.20) against the 540 kB ceiling. Wording: the screen says "Lower roof" for p25 (ADR 0022: p25 is not the eave); "eave" appears only for the value the user states, with a note that the surface model's lower roof was not the eave. **Owner sign-off item:** the house is drawn by default with a schematic roof block (a smaller block up to the upper-roof height); labels and legend say "roof shape schematic", but whether a schematic roof may be default-on is the owner's call. Not done: confirm or remove for tree candidates, a fence source, a Plan-view drawing of massing.

- **P1a (backend of backyard in 3D): built on branch `homeowner/p1a-structures`, PR pending.** `acquire_surfaces` takes a City 20 cm ground and returns a height bundle. `structures` in `pack.json` carries house heights (p25, p95) and tree candidates, `inferred` with sigma and provenance. Studio's build acquires heights when the catalogue offers a DSM and records `dsm: unavailable` with a reason when it does not. Details are in [SPEC.md](SPEC.md#homeowner-track-additions-p1a-built-the-rest-planned-p2-not-built).
- **Decision 4 (tree rule):** built as local maxima in a 5 by 5 cell window (2 m half-width), at least 2 m high, at least 1 m from a footprint, on the parcel plus 2 m. The thresholds are named constants and assumed. User confirm or remove is P1b.
- **Decision 5 (edge term and accuracy):** the edge term is `0.5 x cell_m` (assumed, owner decision still open). The vertical accuracy is not in the STAC catalogue, and the project metadata geodatabase is behind a host that refuses automated clients, so no figure is recorded. Until the owner reads it from the project metadata (Calgary West 2020 for the spike lot) and records it with its source, heights are `unknown`.
- **Decision 6 (stale heights):** the pack flags `stale` when the ground's year is later than the heights' year, with a note. The viewer must show the acquisition date next to every height (P1b).
- **Fences:** `fences` is `[]`. The City source was not checked in P1a.

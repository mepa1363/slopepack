# Homeowner track: phased plan

Decided 2026-11-30 by the owner (first user, a homeowner). Reasons are in ADR [0021](adr/0021-homeowner-track-and-unfrozen-scope.md) to [0027](adr/0027-photo-and-scan-reconstruction-boundary.md). Gates are in [MVP.md](MVP.md#homeowner-track-owner-decision-2026-11-30). Rule: the engine is the only source of numbers.

## Phases

| Phase | Content | Acceptance |
| --- | --- | --- |
| P0 Decisions | ADRs 0021 to 0027, frozen-boundary test, doc updates. No product code. | Docs and the boundary test are in main. |
| P1 Backyard in 3D | House massing and tree candidates from DSM minus DTM (ADR 0022). Change `acquire_surfaces` so a non-HRDEM ground can take heights. Fences from City data where it exists. Drawn in code. | The owner recognises their yard. Heights are `inferred` with sigma. First render stays within the T12 budget. |
| P2 Object library | `objects` schema and migration (ADR 0023), parametric deck, pergola, fire pit, planting and fence, deck clearance in Python checks. Placeholder rules stay `unknown`. | Two alternatives made with no typed numbers; every value traceable. |
| P3 Freehand drawing | Raycast, simplify, close, square, snap, with a correction report (ADR 0024). Ink interaction re-implemented in Studio. | Same as P2 for drawn shapes. |
| P4 Options and chat | Up to three checked options A/B/C. Chat text to typed `EditOp` (ADR 0025), recorded fixtures only. | Same as P2 for chat-made edits; ungrounded numbers rejected. |
| P5 Photo overlay | Camera module with `project_to_pixel`, EXIF intrinsics, 6 or 7 parameter pose (ADR 0026). | Held-out error 10 px or less on the owner's photos, else `unknown`. |
| P6 Spikes | Phone LiDAR scan through the 4-parameter fit. Photogrammetry as an illustrative layer (ADR 0027). | A written finding. No product path without owner approval. |

## Ordering

P0, then P1. P2 needs P1. P3 and P4 each need P2 and can run in either order; chat (P4) is the part that needs a provider decision, so do drawing first if the provider is still open. P5 needs P1 (a model to match). P6 can start any time after P1 and blocks nothing.

One GitHub issue per PR. The test with an exact answer comes first.

## Open decisions

1. **LLM provider for chat (P4).** Not chosen. No code, dependency or secret exists. The data that would be sent is fixed in ADR 0025. A key would come from an environment variable only. Decide before P4 starts.
2. **Deck, pergola and fire-pit rules.** Setback, rail height, maximum height and clearances are PLACEHOLDER. They need the owner's confirmation, and a citation, date and reviewer, before they can show anything but `unknown`.
3. **Phone performance headroom.** The three.js chunk is 526 kB against a 540 kB ceiling. So visuals are drawn in code and instanced, with no GLTF assets. If a phase needs more, raise the ceiling as a recorded decision, not silently.
4. **Tree candidate rule.** The 2 m local-maxima rule found 667 of 1201 cells above 2 m outside the footprint on the owner's lot, so P1 must tune the rule and let the user confirm or remove candidates.
5. **Stale heights.** The federal data is from 2020 and the City terrain from 2022 to 2024. P1 decides how to flag a likely change.

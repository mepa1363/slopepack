# SlopePack MVP definition

The MVP is **Studio v0 on real Calgary lots**. [STUDIO_V0.md](STUDIO_V0.md) holds the product scope and the test matrix (T01–T12). The [certification report](verification/STUDIO_V0_REPORT.md) holds the current evidence. This page says when we call the MVP done, and what is outside it.

Each gate is a separate verdict. Passing one never implies the next.

## Gate 1 · Software-ready (agents can reach this)

- On a fresh clone, `ruff check`, `ruff format --check`, `tsc` and `pytest` pass in CI with `SLOPEPACK_STRICT_TESTS=1`: 0 failures, and no skips other than `optional_tool` tests.
- T01–T11 pass on a recorded main commit. The T12 measurement harness runs and its results are recorded.
- The Studio first-3D-frame JavaScript set is at most 308,000 B gzip and each lazy chunk at most 200,000 B gzip (`viewer/bundle-budget.json`, ADR 0029; this replaces the earlier raw 540 kB three.js ceiling). The portable pack is at most 2 MB on the synthetic lot.
- No Studio module and no pipeline step imports a frozen R&D module (see below). `tests/test_frozen_boundary.py` checks this. Known exception: `cli.py` imports the frozen `scene` and `identity` commands at module level, and the test pins the exact frozen modules it reaches. Follow-up: make those imports lazy. The private-deck replay adapter lives outside `src` and the test does not guard it.
- `docs/verification/STUDIO_V0_REPORT.md` names the verified commit SHA.

## Gate 2 · Field-validated (needs your fieldwork)

- **Decision (2026-11-29, owner):** the internal MVP needs **one** lot: the owner's own property. It is built end to end, with data vintage recorded privately. Full Studio v0 still calls for three lots (simple slope, steep or terraced, obstructed or uncertain); until then, field claims are limited to that single lot.
- Residuals against independent checkpoints are reported per lot.
- That lot has five or more held-out scan-measured checkpoints with p95 absolute residual of 0.10 m or less. If not, scan accuracy is labelled **unverified**.
- T12 budgets are measured on a real laptop and a real phone ([runbook](PERFORMANCE_RUNBOOK.md) once merged).
- Procedure: [FIELD_VALIDATION.md](FIELD_VALIDATION.md).

## Gate 3 · Commercially ready (needs a contractor and rule review)

- One contractor completes the journey J1–J6 with active time logged against the three-hour target ([PILOT.md](PILOT.md)).
- Takeoff defaults are confirmed or replaced by that contractor.
- Retaining-wall rules are `confirmed` with a citation, date and reviewer, or stay labelled as defaults. Lot-grading stays `unknown` until confirmed.
- Nothing claims permit approval, drainage certification or structural adequacy.

## Frozen: outside the MVP gates

The spatial-AI and renderer work is research. Keep it, keep it building in CI, but do not extend it before Gate 2 and do not let it block a gate:

- `docs/SPATIAL_AI_ROADMAP.md`, `docs/rd-v3/`, `docs/spatial-canvas-rd/`, `research/`, `audit/`
- CLI commands `scene`, `identity` and `scan-workspace` (marked experimental in `--help`)
- Image providers (unfrozen in M7, ADR 0029), Blender and path-trace renderers, the private-deck replay adapter

The [Homeowner track](#homeowner-track-owner-decision-2026-11-30) lifts the freeze for named items only.

`surfaces` and `field` stay supported: Studio setup uses them for observations.

## Homeowner track (owner decision, 2026-11-30)

The owner is the first user and a homeowner. This track adds a second path beside the contractor path: address, then a 3D backyard (house, trees, fences), then design ideas by chat text, by placing library objects or by freehand drawing, then up to three checked options (A/B/C), and later the design shown over the owner's own photos. Decisions and reasons are in [ADR 0021](adr/0021-homeowner-track-and-unfrozen-scope.md) to [ADR 0027](adr/0027-photo-and-scan-reconstruction-boundary.md). The phased plan and open decisions are in [HOMEOWNER_PLAN.md](HOMEOWNER_PLAN.md).

**Scope.** Desktop only at first. The engine stays the only source of numbers. Chat, drawing and photos add inputs, not numbers. Every value keeps provenance, status and sigma, and every check returns pass, fail or unknown.

**Unfrozen for this track, and only these items:** the camera and `project_to_pixel` (moved into a non-frozen module), the deck-clearance logic of ADR 0014 (ported to Python checks), the rd-v3 ink interaction (re-implemented, not imported), the parametric object library (issue #107), and structured AI operations (issues #80 and #81). The boundary test holds the FROZEN list; a phase that moves a module out of it edits the list in the same PR and names ADR 0021. The test's ALLOWED_UNFROZEN list is a different thing: modules that look like R&D but are already on the MVP path.

**Unfrozen in M7 ([ADR 0029](adr/0029-yard-designer-stack-and-budgets.md)):** `image_providers`, `fal_images`, `image_experiments` and `render_controls` (Make it real).

**Still frozen:** Blender and path-trace rendering, `object_identity`, private replay, and `scan-workspace` (it applies a free uniform scale, which measured work does not allow). No Pillow. Photogrammetry is a later spike only.

**Gates** (each is a separate verdict, like the three above):

| Phase | Acceptance |
| --- | --- |
| P1 Backyard in 3D | The owner recognises their yard. House and trees show as `inferred` with sigma. First render stays within the T12 budget. |
| P2 to P4 Objects, drawing, options and chat | Two alternatives are made with no typed numbers, and every value in them is traceable to the engine. |
| P5 Photo overlay | Held-out photo error is 10 px or less on the owner's photos. If not, the overlay shows `unknown`. |

Nothing in this track weakens Gates 1 to 3. A phase that touches a frozen module edits the list in the boundary test and names ADR 0021.

## Real-world work only you can do

| Need | Why an agent cannot do it |
| --- | --- |
| Three consented lots and independent checkpoints | Needs owners, a surveyor and consent |
| Contractor pilot and takeoff confirmation | Needs a contractor |
| Confirming a municipal rule | A legal interpretation. Only you, the City or a professional may set `confirmed` |
| Physical phone and laptop performance runs | Needs the devices |

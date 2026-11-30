# SlopePack MVP definition

The MVP is **Studio v0 on real Calgary lots**. [STUDIO_V0.md](STUDIO_V0.md) holds the product scope and the test matrix (T01–T12). The [certification report](verification/STUDIO_V0_REPORT.md) holds the current evidence. This page says when we call the MVP done, and what is outside it.

Each gate is a separate verdict. Passing one never implies the next.

## Gate 1 · Software-ready (agents can reach this)

- On a fresh clone, `ruff check`, `ruff format --check`, `tsc` and `pytest` pass in CI with `SLOPEPACK_STRICT_TESTS=1`: 0 failures, and no skips other than `optional_tool` tests.
- T01–T11 pass on a recorded main commit. The T12 measurement harness runs and its results are recorded.
- Every Studio JavaScript chunk is under 500 kB, except the three.js vendor chunk (about 526 kB), which is a recorded review decision: the owner accepted it on 2026-11-29. It has a hard 540 kB ceiling in `tests/viewer/test_bundle_size.py`. The portable pack is at most 2 MB on the synthetic lot.
- No MVP code path imports a frozen R&D module (see below).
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
- Image providers, Blender and path-trace renderers, the private-deck replay adapter

`surfaces` and `field` stay supported: Studio setup uses them for observations.

## Real-world work only you can do

| Need | Why an agent cannot do it |
| --- | --- |
| Three consented lots and independent checkpoints | Needs owners, a surveyor and consent |
| Contractor pilot and takeoff confirmation | Needs a contractor |
| Confirming a municipal rule | A legal interpretation. Only you, the City or a professional may set `confirmed` |
| Physical phone and laptop performance runs | Needs the devices |

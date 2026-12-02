# Yard Designer M1 verification (design document and ops)

Seven PRs, stacked, none merged: M1-01 #158, M1-02 #159, M1-03 #160, M1-04 #161, M1-05 #162 (each on the one before), M1-06 #163 and M1-07 #164 (both on M1-05). Nothing visual changed.

## What is built

| Task | What |
|---|---|
| M1-01 | `schema/design_ops.schema.json` (add, update, remove, set_option, paint, batch); TS and pydantic generated from it, checked in CI; hand-written subset validator in TS guarded by a keyword test. ADR 0029 D10 to D15. |
| M1-02 | Draft v3 (stamps, plants, paint, tombstones); v1 to v2 to v3 migration; v3 is refused by older readers. |
| M1-03 | `design_ops.apply` (Python) and `applyOp` (TS) on plain JSON, with canonical JSON writers; shared fixtures give byte-identical results. |
| M1-04 | Client `History` (cursor, snapshots every 50 ops, undo and redo), `optionView`, `copyOptionOp`. |
| M1-05 | Op-log API: `GET /design`, `POST /design/ops` (optional `base_cursor`), ADR 0030. Log in `.studio/design/oplog.jsonl`, committed by file hash. |
| M1-06 | Client sync: optimistic apply, 300 ms debounce, rebase on 409 `stale_revision` (3 tries), back-off on `busy`, offline queue in storage, posts chunked at 200 ops. |
| M1-07 | Chat replies compile to one `batch` (origin `chat`); P4 goldens first; ops golden per fixture. |

## Measured

- TS tests: 147 on the M1-06 branch (13 are sync tests), 134 on the M1-07 branch; Python/TS parity fixtures (`tests/fixtures/yard/ops`) agree byte for byte.
- Chat: 7 applying fixtures; reply text and objects equal the P4 goldens apart from `provenance.sigma_v_m`. ADR 0025 `test_chat.py` passes unedited.
- Studio, yard, option-summary and docs suites on the M1-05 branch: 256 passed (17.5 min).
- Full suite on the M1-07 branch (strict, 45 min): 1309 passed, 2 skipped, 3 failed, 4 errors. The 4 errors were `test_render_three` needing `npm run build:spatial` (an environment step; passes after it). The 3 failures were mine and are fixed on the branch that caused each: `slopepack.canonical` and `design_ops*` unclassified in the frozen-boundary test (M1-03), the word "met" in the oplog docstring (M1-05), and the key scan hitting the new chat golden folders (M1-07). Those tests and the chat suites were re-run and pass; the whole suite was not re-run after the fixes.

## Behaviour changes to know

- Upgrading drafts to v3 changes `check_signature`, so existing projects show checks `stale` once.
- Added objects (hand ops and chat) have `sigma_v_m` null; a geometry change clears it. The checks sample the ground themselves. P4 stored a sampled value.
- `Note` is 400 characters; an `update` with a `note` sets `provenance.method` and `acquired`.
- `POST /design/ops` does not run checks (returns `stale`, `engine_values: {}`); Recalculate does.

## Open

- The log file is rewritten whole per post and GET returns the whole log; long sessions slow down. Compaction is not built.
- `design_ops.validate` checks only that chat `text` is present; the full ADR 0025 rule (number is in the user's words) is enforced in `editops`/`grounding` before compile.
- List caps and the footprint-versus-size check exist only in the Python `Draft` backstop, not in TS apply.
- `Draft.paint` and the plant and stamp engine checks are not wired to the engine yet.
- Sync is not wired into the Studio UI and has no end-to-end test against the real HTTP server.
- A local undo is dropped (`undoLost`) when a rebase meets another client's change.
- A relative chat resize is logged as the absolute new value (`src: text` with the user's words), not a `delta_`.
- `append_chat_batch` falls back silently to restarting the log when the digest differs, and replays the whole log per chat message; a failing log write after publish fails the job.
- Chat edits still publish through the checked path (undo stack, checks), not `POST /design/ops`.

M2 is not started.

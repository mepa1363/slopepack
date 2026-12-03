# Yard Designer M6 verification (options, starters, chat)

Five PRs, none merged, all from `main`: M6-01 #254 (issue #234), M6-02 #262 (#235), M6-03 #252 (#236), M6-04 #269 (#237), M6-05 #257 (#238). Nothing is mounted in an app: the Yard HUD has no shell yet, so every UI part is a pure model with a test plus a thin Solid component.

## What is built

| Task | What |
|---|---|
| M6-01 | `hud/options-model.ts` (tabs, create, rename, duplicate, delete as `set_option` ops on the one log), `OptionRibbons.tsx`. Duplicate A to B, delete B, undo gives B back with the same ids (test). |
| M6-02 | Engine: `summary.wall_length_m` and `summary.wall_max_height_m`, check `STEP_VERSION` 8, ADR 0028 amended. Viewer: `compare-model.ts` (rows in spec §7.1 order, each cell holds the engine quantity by reference, test uses `===` against the fixture), `Compare.tsx`, `camera-link.ts` (synced poses, no echo). |
| M6-03 | `starters.py`: three layouts as `template` ops, deterministic (sha256 test), ids from seed, slot, a draft digest and the role. `GET /starters/{A,B,C}` offers them to an empty option; `/design/ops` accepts `template`. |
| M6-04 | `POST /chat` with `propose: true` returns the compiled `chat` batch and publishes nothing. `/design/ops` accepts a `chat` op only if its canonical hash was issued for the exact current draft. `chat-model.ts` (ghost, accept = one `batch`, reject = nothing, hidden without a key) and `ChatPanel.tsx`. ADR 0025 and 0030 notes. |
| M6-05 | `history-model.ts` (timeline with origin icons, `scrubDoc` = `History.docAt`, `commitScrub` through undo/redo) and `HistoryStrip.tsx`. Test: the scrubbed document equals fold(ops[0..k]) for every k, redo tail included. |

## Measured (each on its own branch)

- Viewer `npm test`: 316 (M6-01), 315 (M6-05), 320 (M6-02), 317 (M6-04); `tsc --noEmit` clean.
- M6-03: `tests/test_starters.py` and `tests/studio/test_starter_offer.py` 20 pass; frozen-boundary and rule-wording pass (180 with the Studio suites).
- M6-02: option summary, golden pack, provenance, frozen boundary, rule wording: 188 pass.
- M6-04: chat, chat ops, chat propose and design-ops endpoint suites: 52 pass before the review fixes, then the changed files re-run (propose 9, endpoint 8).
- Not run: the full strict suite (45+ min) on any M6 branch, the Playwright and bundle-budget suites, and anything on real hardware (hardware budgets stay `unknown`).
- Failing first was shown for M6-02 (engine and Compare), M6-03, M6-04 (Python). For M6-01 and M6-05 the model and its test were written together.

## Differences from the plan and spec

- **M6-01 does not use `/options`.** `DELETE /options/X` writes no tombstones and restarts the log, so "undo restores B" cannot hold through it. The ribbons use `set_option` ops through `/design/ops`; P4 Studio keeps `/options`. After such ops checks are `stale`.
- **Wall face area and steps** (spec §7.1) are not in `checks.json`. Compare shows them unknown with a reason. An engine value is a follow-up.
- **Starters** use the parcel, the largest footprint and the ground. The sun map, slope classes and a back door (spec §7.3) are not used yet: no sun-map artifact or back-door data exists on a lot.
- **Chat test** uses "make the deck 2 feet wider" (the chat schema has no patio; stamps wait for their checks, spec §7.4).
- **`/design/ops` origins:** `hand` and `template` are open to the client; `chat` only for server-issued batches. A `template` op is not issued by the server (reviewer's note), so a client can post one with any level; hand ops already could.

## Behaviour changes to know

- Check `STEP_VERSION` 7 to 8: existing lots show checks stale once. `golden_pack_numbers.json` gains five wall-total keys.
- Accepted chat ops leave checks stale ("Not checked yet" in the reply). P4's apply-at-once chat still checks.
- New file `.studio/design/issued.json` (hashes of proposed chat batches, last 50).
- The starter op date is the server's local day, so an offer's hash changes at midnight.

## Open

- Mount OptionRibbons, Compare, ChatPanel and HistoryStrip in a Yard shell; connect `CameraLink`, the chat ghost and `onPreview` to the scene.
- An on-screen undo prompt after deleting an option (strings exist).
- Engine values for wall face area and steps; sun map, slope classes and back door for starters.
- Merge conflicts to expect: #252 and #269 both edit the `/design/ops` route in `server.py`; #252, #254, #257, #262 and #269 each append to `hud/copy.ts` and `hud/tokens.css`.

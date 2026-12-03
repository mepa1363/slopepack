# Yard surface: Compare, chat and history (M6 wired into the app)

Issue #316. Surface folder: `viewer/src/yard/app/surfaces/compare/` (verb `compare`, key 6). No app-core file, `scene3d.ts`, `viewport.ts` or other surface is edited.

## What the panel holds

| Part | Where | Behaviour |
|---|---|---|
| Compare | `Panel.tsx` + `hud/Compare.tsx` | Two options (a picker appears with 3). Two plan views (SVG) share one camera through `CameraLink` (drag to pan, wheel to zoom, no echo). The table is `compareRows(checks.json)`: engine quantities by reference, status badges, unknown cells say why. Stale checks show a note. |
| Chat | `hud/ChatPanel.tsx`, `api.ts` | `GET /chat` decides visibility; no key means hidden with the server's reason. Send posts `propose:true` and polls the job. A proposal shows a summary card and a gold ghost outline in the 3D scene. Accept dispatches the server's one `batch` (origin `chat`; one undo step); Reject adds nothing. Leaving the verb drops a pending proposal. |
| History | `hud/HistoryStrip.tsx` | One dot per op with origin icon. Moving the slider previews `docAt(k)` (blue outline in the scene, nothing changes); release commits through undo/redo. Back to the head restores. |

## Tests (written first; they failed on missing modules before the code existed)

- `viewer/tests/yard/compare-plan.test.ts`, `compare-surface-api.test.ts`, `compare-surface-state.test.ts`: exact pose to view box, API body bytes and job polling, accept = one `batch` equal to the golden `widen_feet`, reject = nothing, scrub preview equals `history.docAt(k)` for every k and moves nothing, commit then head restores. `npm test`: 576 pass.
- `tests/studio/test_compare_journey.py` (Playwright, `?renderer=webgl`, strict under `CI`): two options with engine checks; the table's "Soil to dig out" cell equals the engine `cut_m3`; synced views; fake chat provider (`FakeProvider("widen_feet")`, no network, key env only set to a dummy); ghost, accept (log grows by exactly one `chat` batch), reject (log unchanged), scrub preview then commit then restore; no page errors. A second test: no key hides chat with "Chat is off".
- `tests/studio/test_yard_app.py` layer list now `compare,light`.

## Measured

`npm test` 576/576, `tsc --noEmit` clean, `ruff format --check .` clean, journey and app tests 5 passed, node-coverage, hud-copy, layering, bundle-budget, rule-wording and frozen-boundary tests pass. The full strict suite was not run by this session (see the PR). No hardware measurement: phone numbers stay `unknown`.

## Differences from the UI guide (to decide)

- Chat and History live inside the Compare panel (the only per-verb hook); they disappear on other verbs. UI §5.17 wants a right drawer and §5.14 a strip above the drawer. Moving them needs an app-shell slot.
- The side-by-side views are 2D plan SVGs, not 3D: the viewport has one fixed camera and no terrain yet. Swap in `ctx.ground` (yard-app-core) when it lands; `planOrigin` is the only place that assumes the doc centre.
- The ghost is a flat outline, not on terrain.
- "Choose A / Chosen" (§5.15) and Make it real are not built here (Make it real: yard-surf-light).
- `AppContext` has no project id, so the surface reads `sp-active` like `mount.ts`. A `projectId` on the context would remove the duplicate.
- Chat targets the left card's option; the store has no "current option" yet.
- Accepted chat ops leave checks stale (M6-04); the table says so.
- Wall face area and steps stay `unknown` (not in `checks.json`).

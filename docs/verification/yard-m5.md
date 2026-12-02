# Yard Designer M5 verification (Paint and Draw)

Three PRs, none merged: M5-03 #189 (on main), M5-01 #190 (on main), M5-02 (on M5-03 and M5-01; it also holds the merge of #190). The owner merges.
M2 (scene, cameras, HUD) was not available (`gh pr list --search "M2-"` showed only the M2-00 prep PR #191, no scene, camera or HUD), so everything that needs it is **blocked**, not stubbed. Main's CI was still running when this started (no run red).

## Built

| Task | What | Test |
|---|---|---|
| M5-03 (data layer) | `paint` design op in Python (`slopepack.paint`) and TS (`yard/doc/paint.ts`, own sync SHA-256). Sparse 0.10 m lattice in EPSG:2955; runs plus hash in Draft v3 `paint`. | 1.0 m disk = 316 cells, counted in integers; `paint.json` byte-identical in both languages. |
| M5-02 (logic) | `paint` `mode: "fill"` (ring, even-odd); `yard/interact/drawn-ops.ts`: patio = one `batch` (terrace stamp at mean existing ground + pavers fill); lawn = lawn fill. | Plane z = 0.2 y, 4 x 6 ring: level 2.20, 2400 cells; one undo restores the document byte for byte. |
| M5-01 (logic) | The P3 helpers moved to `yard/interact/freehand.ts` (Studio re-exports). | ADR 0024 tests unchanged in `tests/test_drawing.py`. |

## Differences from the plan (owner to confirm)

- **M5-01:** `studio/drawing.ts` has no geometry correction; the ADR 0024 cleaner is the engine (`drawing.py`) and the viewer computes no geometry. I did not port it to TS.
- **M5-03:** the draft holds the raster as runs plus hash, not a PNG reference (spec §4.1/§6.5 edited, ADR 0029 M5-03 notes). Needed so `apply` is pure in both languages.
- **M5-02:** bed, fence and path are not built here: beds and fences stay on the P3 `/objects/drawn` route until M4's kinds; path waits for the M3 `path` stamp. The level is a preview default (`src: default`); the engine stays the authority.

## Blocked on M2 (not started)

- M5-01 pointer UI and restyled correction report (needs the M2 scene, cameras, HUD).
- M5-03 TSL splat blend and triplanar sampling (needs the M2 terrain material).
- M5-04 near-field grass (TSL, instanced; ID-pass test needs M2).
- M5-05 wind field and idle pause (needs the M2 loop; `render/loop.ts` has a fake clock but no idle concept).
- The CPU `heightAt` for `meanGround` comes from M2-01.

## Measured

Tests only. Phone numbers: `unknown` (no device run, no render work built).

## Open decisions

1. One paint raster per draft, not per option (copying an option does not copy paint). Per option needs `option` on the op.
2. No eraser class; no per-stroke provenance record on the paint layer.
3. Stroke points are range-checked to 0..1e7 only, not to the lot.
4. Chat-origin paint is refused until strokes have a grounding rule.
5. Mean-ground rounding (0.01 m) and whether the engine recomputes the level.
6. A patio is a stamp plus pavers paint, not an object kind (ADR 0023/0024).
7. The plan's "disk at the origin" is a lattice point (0, 0), outside EPSG:2955 extents.
8. Not done from review: the fill parity fixture has one convex ring (no concave, bow-tie, collinear or vertex-on-row-centre cases); `meanGround` skips cells with no ground without a coverage threshold and samples every cell (slow for very large shapes on a phone).

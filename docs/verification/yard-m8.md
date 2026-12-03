# Yard Designer M8: reality capture (verification)

Status: M8-01 section below. M8-02 has its own section on its branch (`docs/verification/yard-m8-02.md`
and `docs/research/m8-reality-view.md`).

## M8-01: LiDAR scan field trial through the 4-parameter fit

| Check | Result |
| --- | --- |
| Existing scan-fit tests (`tests/test_fuse.py`) | pass, solver unchanged |
| Synthetic recovery within 1 mm and 0.01° | **pass** (`tests/test_fitted_scan_layer.py`, 4 cases) |
| Worst error, no noise | 3.1e-10 m, 2.8e-12° |
| Worst error, 0.5 mm noise on each scan point | 0.16 mm, 0.0007° |
| Fitted scan in `pack.json`, with status, sigma and the four parameters | pass |
| Layer toggle in the packaged viewer (labelled with sigma and "accuracy unverified") and Studio 3D ("Fitted scan (3D, accuracy unverified)") | pass (typecheck, node test); not screenshotted, see below |
| **Gate 2: residuals on the owner's lot** | **`unknown`** |

Gate 2 is `unknown`: there is no scan of the owner's lot in this repository or session, so no
checkpoint residual exists. Nothing here estimates one. The synthetic figures above are
consistency figures on exact data, not field accuracy (ADR 0012).

### What the owner must supply for Gate 2

- A LiDAR scan of the lot (PLY, metric, gravity-aligned) with `scan.json` metadata (ADR 0012),
  plus a confirmed ground-only file or `hard_ground` polygons.
- At least five held-out surveyed checkpoints on scan-measured cells (`--checkpoints`), so the
  95th-percentile residual can be tested against 0.10 m.

### Not done here

- `scripts/measure_perf.py` counts a pack as `with_scan` only for `alignment_scan`, so a fused pack
  with `fitted_scan` is measured against the stricter no-scan budget (never a false pass).
  Hardware budgets stay `unknown` until measured on a device.
- Points on the WebGPU renderer were not looked at on screen; the Studio layer relies on the
  sprite upgrade for points larger than 1 px.
- No screenshots at desktop and 390 × 844 from both renderers: they need a fused pack with a scan,
  which exists only as the synthetic test lot. Nothing was invented.

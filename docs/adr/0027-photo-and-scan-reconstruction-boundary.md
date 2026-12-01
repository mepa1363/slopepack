# 0027. Photo and scan reconstruction boundary

Status: accepted (owner decision, 2026-11-30). Spike only; no product code.

## Context

Photogrammetry can build a 3D model from ordinary photos. Without ground control it has
no metric scale and no gravity direction. Phone LiDAR scans are metric and gravity-aligned.
The engine treats these two inputs differently, and mixing them would break accuracy.

## Decision

- **Metric, gravity-aligned scans only** enter `fuse`, with the 4-parameter fit
  (x, y, z, heading). No free scale, no tilt, ever (CLAUDE.md, ADR 0012).
- **Photo-only reconstruction has no metric scale.** Fitting it needs a free scale, which
  the 4-parameter rule forbids for measured work. So it is a separate illustrative layer.
  It never enters `fuse`, `derive` or `check`. It has a full provenance record: source,
  method, date, `status: inferred`, `sigma_from: assumed` and an explicit, large `sigma_v_m`
  that the spike must justify. It also has an `illustrative: true` flag, and `fuse`, `derive`
  and `check` refuse any input that has it. `illustrative` is a flag, not a status value; the
  status vocabulary (`measured`, `user-confirmed`, `inferred`, `designed`) does not change.
- **Scale from a photo reconstruction is never promoted** to a measured value, even if a
  known object appears in the picture. A user-confirmed length can label the layer, not
  raise its status.
- **Photogrammetry is a P6 spike only.** The spike answers whether a useful illustrative
  layer is possible. It adds no dependency and no product path unless the owner approves
  it afterwards. The phone LiDAR scan is different: it is a field trial of the existing
  metric-scan path (ADR 0012), judged by the Gate 2 residual rules.

## Consequences

- The scan path and the photo path cannot contaminate each other.
- The frozen `scan-workspace` command (free uniform scale) stays frozen (ADR 0021).

## Test that would catch a wrong assumption

A test feeds `fuse` a scan whose metadata says `photo_reconstruction` or has no metric
flag, and expects a refusal. A test asserts the fit still has exactly four free
parameters (the existing T06 recovery test). The P6 spike adds any photo-reconstruction
module to FROZEN in `tests/test_frozen_boundary.py` in the same PR, so the boundary test
then guards it. Today no such module exists, and the test cannot assert anything about it.

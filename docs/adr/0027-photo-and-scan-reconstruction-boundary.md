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
  It is labelled illustrative, carries no `sigma_v_m` that anything can rely on, and never
  enters `fuse`, `derive` or `check`.
- **Scale from a photo reconstruction is never promoted** to a measured value, even if a
  known object appears in the picture. A user-confirmed length can label the layer, not
  raise its status.
- **Photogrammetry is a P6 spike only.** The spike answers whether a useful illustrative
  layer is possible. It adds no dependency and no product path unless the owner approves
  it afterwards. The same applies to the phone LiDAR scan spike.

## Consequences

- The scan path and the photo path cannot contaminate each other.
- The frozen `scan-workspace` command (free uniform scale) stays frozen (ADR 0021).

## Test that would catch a wrong assumption

A test feeds `fuse` a scan whose metadata says `photo_reconstruction` or has no metric
flag, and expects a refusal. A test asserts the fit still has exactly four free
parameters (the existing T06 recovery test). The frozen boundary test asserts no
photo-reconstruction module is imported by `fuse` or any pipeline step.

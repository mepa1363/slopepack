# 0026. Photo camera matching

Status: accepted (owner decision, 2026-11-30). Code in P5.

## Context

The homeowner wants the design shown over their own photos. That needs the pose of the
camera for each photo in the lot frame. The photo is an illustration. It is not a measurement.

## Decision

- **Inputs.** JPEG only. Intrinsics come from EXIF (focal length, 35 mm equivalent or
  sensor size). A photo without usable EXIF has an unknown focal length.
- **Fit.** The user pairs image points with 3D points on the model (house corners, fence
  posts). Solve 6 parameters (position and orientation), or 7 when the focal length is
  unknown. This fit is for a camera pose. It is not a scan fit, so the 4-parameter rule
  for scans does not apply, and no scale or tilt is added to any scan.
- **Status.** The pose is `inferred`, with the reprojection error in pixels reported.
- **Unknown, never a guess.** Fewer than 4 point pairs, or a degenerate layout (points
  collinear, or nearly coplanar for the 7-parameter fit), returns `unknown` with a reason
  and no overlay.
- **Label.** Every overlay says "illustrative" on the image and in the export.
- **Photos never change terrain.** No photo feeds fuse, derive or any check.
- **Photos stay out of client packs.** They are private to the lot folder.
- **Lens distortion.** Phone wide-angle and ultra-wide lenses distort. P5 uses the main lens
  only at first. A photo whose EXIF names an ultra-wide lens returns `unknown`, unless a
  distortion model is added later and tested.
- **Minimum pairs.** At least 5 point pairs: 4 to fit and 1 held out. With fewer, the result is
  `unknown`.
- **Gate.** The held-out error is at most 10 px, measured on the image's long side of 1600 px
  (about 0.6 percent of the width; scale the figure for other sizes). Otherwise the overlay shows
  `unknown` (see `docs/MVP.md`). The owner's photos are private and cannot be in CI, so this is
  a recorded gate verdict, like Gate 2: the owner runs it, and the result goes in a verification
  note with the commit SHA. CI tests only the synthetic camera below.

## Consequences

- The overlay is useful and honest. A bad match is visible as `unknown`, not as a pretty
  wrong picture.
- No Pillow: JPEG decoding uses the browser. EXIF reading is a small parser or happens in
  the browser. Adding any dependency needs the owner's approval first.

## Test that would catch a wrong assumption

P5 builds a synthetic camera with known pose, projects 6 known 3D points, and expects the
solve to return the pose within tolerance and pixel error near zero. Three pairs, or four
collinear pairs, must return `unknown`. The 10 px gate is not a CI test; it is the recorded verdict above.

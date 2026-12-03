# 0021. Homeowner track and what is unfrozen

Status: accepted (owner decision, 2026-11-30).

## Context

`docs/MVP.md` freezes the spatial-AI and renderer work until Gate 2. The owner is the
first user and is a homeowner. They want this path: address, then a 3D backyard (house,
trees, fences), then design ideas by chat text, by placing library objects or by freehand
drawing, then up to three checked options (A/B/C), and later the design shown over their
own photos. Part of that path needs code that sits inside the frozen area or does not
exist yet. The freeze should lift only for the pieces this path needs.

## Decision

The freeze lifts now, for the homeowner track only, and only for these items:

- **Camera and `project_to_pixel`.** `scene_contract` is already on the MVP path (it is in
  ALLOWED_UNFROZEN, not frozen), and the Camera type lives there (`SceneManifest.cameras`). The
  frozen `render_controls` imports it. In P5, extract `Camera` and `project_to_pixel` into a new
  `slopepack.camera`. `scene_contract` re-exports them, so the frozen modules do not change.
  "New code imports from `camera`" is a review rule. The boundary test does not enforce it.
  **Done in M7-03 (P5).** `Camera`, `Perspective`, `Orthographic`, `Point3`, `StableID` and
  `project_to_pixel` moved to `slopepack.camera`, which imports nothing from `scene_contract`.
  `scene_contract` re-exports them as the same objects (`scene_contract.Camera is camera.Camera`),
  so the frozen modules did not change. `slopepack.camera` is in ALLOWED_UNFROZEN in
  `tests/test_frozen_boundary.py`: Studio reaches it through the photo overlay
  (`studio/photos.py`, ADR 0026), which also reaches the new `exif` and `photo_pose` modules.
- **Deck clearance.** Port the logic of ADR 0014 (deck height above ground, clearance at
  the far end) from the viewer to Python checks, so the engine owns the number.
- **Ink interaction.** Re-implement the rd-v3 native-surface ink interaction in Studio. Do
  not import `docs/rd-v3` code.
- **Parametric object library.** Issue #107, narrowed: objects drawn in code (ADR 0023). No
  licensed or downloaded assets, no GLTF.
- **Structured AI operations.** Issues #80 and #81, narrowed: only the typed `EditOp` schema and
  its checks (ADR 0025). Both issues also touch frozen `object_identity` and issue #97; that
  part stays frozen and out of this track. Re-scope the issues before P2 starts.

These stay frozen (image providers, `fal_images`, `image_experiments` and `render_controls` unfreeze in M7, ADR 0029): Blender and path-trace rendering,
`object_identity`, private replay, and `scan-workspace`. `scan-workspace` applies a free
uniform scale, which measured work does not allow (CLAUDE.md: scans solve exactly four
parameters).

The first release is desktop-only. No LLM provider is chosen (ADR 0025). No Pillow.
Photogrammetry is a later spike only (ADR 0027).

`tests/test_frozen_boundary.py` holds an explicit FROZEN list. Its ALLOWED_UNFROZEN list names
modules that look like R&D but are on the MVP path, and the test checks they are reachable. A
phase that moves a module edits the lists in the same PR as the code and names this ADR. The
boundary test covers Studio and the pipeline steps. It does not cover `cli.py`, which imports
the frozen commands at module level today; that is pinned in the test and fixed by a follow-up
(import them lazily).

## Consequences

- The engine stays the only source of numbers. Chat, drawing and photos add inputs, not
  new number sources.
- A module moves out of the frozen set only by a deliberate edit to the test.
- The freeze for everything else is unchanged and still blocks no gate.

## Test that would catch a wrong assumption

`tests/test_frozen_boundary.py` walks the imports of `studio/*.py` and `steps/*.py` (not
`steps/scene.py`) and fails if any reaches a FROZEN module. A negative test with a synthetic module proves
the detector can fail.

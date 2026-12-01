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

- **Camera and `project_to_pixel`.** Move them out of the frozen scene contract into a new
  non-frozen `camera` module, in the phase that needs them (P5). Move, do not import.
- **Deck clearance.** Port the logic of ADR 0014 (deck height above ground, clearance at
  the far end) from the viewer to Python checks, so the engine owns the number.
- **Ink interaction.** Re-implement the rd-v3 native-surface ink interaction in Studio. Do
  not import `docs/rd-v3` code.
- **Parametric object library.** Issue #107. Objects are drawn in code (ADR 0023).
- **Structured AI operations.** Issues #80 and #81, under ADR 0025.

These stay frozen: image providers and `fal_images`, Blender and path-trace rendering,
`object_identity`, private replay, and `scan-workspace`. `scan-workspace` applies a free
uniform scale, which measured work does not allow (CLAUDE.md: scans solve exactly four
parameters).

The first release is desktop-only. No LLM provider is chosen (ADR 0025). No Pillow.
Photogrammetry is a later spike only (ADR 0027).

`tests/test_frozen_boundary.py` holds an explicit FROZEN list and an explicit
ALLOWED_UNFROZEN list. A phase that unfreezes a module edits the lists in the same PR as
the code and names this ADR.

## Consequences

- The engine stays the only source of numbers. Chat, drawing and photos add inputs, not
  new number sources.
- A module moves out of the frozen set only by a deliberate edit to the test.
- The freeze for everything else is unchanged and still blocks no gate.

## Test that would catch a wrong assumption

`tests/test_frozen_boundary.py` walks the imports of `studio/*.py` and the pipeline steps
and fails if any reaches a FROZEN module. A negative test with a synthetic module proves
the detector can fail.

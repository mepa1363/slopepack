# 0016. Deterministic renderer selection

Status: accepted for Spatial AI R&D after the matched bake-off.

Use Three.js for the interactive viewer and as the deterministic render fallback.
Use Blender Cycles CPU as an optional offline renderer when smoother shadows are
useful. Eevee remains an optional fast preview path. Cycles Metal is available
for additional experimentation. The observed clay variation and higher memory
on the validation host leave CPU as the default Blender mode. Studio v0 uses its
existing offline build and has no renderer service or Blender dependency.

## Reproduce the comparison

```sh
npm --prefix viewer ci
npm --prefix viewer run build
npm --prefix viewer run build:spatial
out=$(mktemp -d)
uv run python -m tests.render_bakeoff --output "$out/evidence" --blender /path/to/Blender --metal
uv run pytest -q tests/test_render_bakeoff.py tests/test_render_three.py tests/viewer/test_viewer.py
```

Use the command without `--metal` to compare Three.js, Eevee and Cycles CPU on
hardware without the tested Metal device. The full Apple Silicon evidence uses
Blender 4.5.17 LTS and Chromium SwiftShader. The comparison runs flat development
and stepped held-out cases with both design alternatives and three camera types.
Each pair binds to the exact same accepted scene and camera. Geometry uses the
same units and effective objects. The fixed daylight, fill and material colours
share lighting intent. The backends use different display tone mapping.

The [raw scorecard and matched frames](../../tests/fixtures/spatial/render-bakeoff)
record per-view projections, geometric error, visible mask probes, object and
validity agreement, edge overlap and axial depth disagreement. Blender engines
share the same pixel-center BVH control passes. The recorded Blender RGB wall
edge was also checked against its controls in the B2 integration test.
First-render timing includes process launch. Repeat timing measures a fresh
launch after the first run has warmed OS caches. Peak RSS is the platform
process-timer measurement, which omits GPU VRAM and does not sum the full
process tree. The SwiftShader timing describes the offline harness.

## Visual observations and maintenance

The flat eye-level view exposed regular bands from shadow self-intersection in
the first Three.js pass. A fixed shadow depth bias removed the bands without
changing mesh geometry or machine controls. The matched stepped oblique frames
show the retained geometry and roof/keep boundaries. Three.js presents brighter
colours, while the Blender frames have softer shadow and tonal transitions.
The renderers use plain synthetic materials and direct lighting. These frames
evaluate alignment and basic shading, with no photorealism claim.

Three.js remains the existing MIT-licensed interactive runtime. Blender is a
separately executed GPL-licensed application. The adapter carries maintenance
for its Python API, renderer settings and host driver differences. The project
does not distribute a Blender binary. The optional Three.js path tracer was
left out because these modes already provide an interactive path and a local
offline reference. Any future candidate should use the same bindings and
control metrics.

Engineering calculations and pass/fail/unknown decisions stay in the model
and check engine. Rendered similarities and display colours are evidence
about visualization.

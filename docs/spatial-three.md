# Offline Three.js control renderer

The portable renderer reads the versioned scene manifest and its hashed effective
geometry. It uses the same axis transform as Studio v0 with a separate JavaScript
bundle. It runs on the existing local Chromium dependency. The interactive viewer
continues to load its normal package and never loads this extra bundle.

## Reproduce

```sh
cd viewer
npm ci
npm run build:spatial
cd ..
out=$(mktemp -d)
uv run python -m tests.spatial_benchmark --output "$out/corpus" --split development
uv run python -m slopepack.render_three "$out/corpus/flat-development/scene-b/scene.json" --camera camera:overview --output "$out/three"
uv run pytest -q tests/test_render_three.py
```

Set `--camera camera:eye-level` to reproduce the occlusion frame in the
[synthetic RGB and clay goldens](../tests/fixtures/spatial/three-v1). The
golden index records the exact passing hashes, camera and scene revision.
Repeated renders on the same browser and software graphics stack are checked
byte for byte. Cross-platform checks measure pixel locations, depth and IDs
against the corpus. PBR colour and shadow rasterization can vary with drivers.

## Output

Each render writes `render.json`. It binds the scene, accepted surface, design
revision, camera and exact JavaScript bundle by SHA-256 and records the rendering
settings. `run.json` records renderer timing and host information. All passes
use the same dimensions and upper-left origin. Arrays are tightly packed in
row-major order. Sample centers are at integer pixels plus one half.

| Artifact | Encoding |
| --- | --- |
| `rgb.png`, `clay.png` | sRGB display PNG with fixed directional shadows, diffuse fill and exposure |
| `object-id.u32`, `semantic-id.u16` | Little-endian integer IDs. Zero is background. The manifest maps IDs to source objects, kinds, roles and protected status. |
| `depth.f32`, `valid.u8` | Positive axial metres along the camera's forward axis and an explicit 0/1 validity mask. Invalid depths are NaN. |
| `edges.u8` | Semantic boundaries and neighbouring depth jumps over 0.20 m on the shared pixel grid. |

Raster depth ordering gives coplanar planting, play and line overlays precedence
while keeping their projected coordinates and reported depths tied to source
geometry. Pack engineering quantities continue to come from the spatial model
and check engine. Normals and photorealism evaluation are outside this adapter.

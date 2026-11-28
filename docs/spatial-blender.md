# Optional Blender renderer

The adapter invokes a separately supplied Blender executable in background
mode. It uses the portable scene's verified effective geometry and camera.
Eevee and Cycles produce RGB and clay PNGs with fixed lighting intent, eight
samples, and AgX display mapping. The same Blender mesh and camera grid drive
a pixel-center BVH pass for deterministic IDs and axial metric depth. Edges,
semantic IDs and validity use the shared control convention.

Run the optional test and regenerate a selected fixture:

```sh
export SLOPEPACK_BLENDER=/path/to/Blender
out=$(mktemp -d)
uv run python -m tests.spatial_benchmark --output "$out/corpus" --split development
source="$out/corpus/flat-development/scene-b/scene.json"
uv run python -m slopepack.render_blender "$source" --camera camera:overview --output "$out/eevee" --blender "$SLOPEPACK_BLENDER" --engine eevee
uv run python -m slopepack.render_blender "$source" --camera camera:eye-level --output "$out/cycles" --blender "$SLOPEPACK_BLENDER" --engine cycles --device cpu
uv run pytest -q tests/test_render_blender.py
```

On Apple Silicon, select `--device METAL` for Cycles. The [synthetic contact
sheet and raw evidence](../tests/fixtures/spatial/blender-v1) include two
paired Three.js cameras, Eevee, Cycles CPU and Cycles Metal on Blender 4.5.17
LTS. Their scene, camera and revision hashes match. The largest measured
projection error was about 0.000011 px. The report records actual selected
Cycles devices, host graphics, phases of timing and triangle position error.

Controls repeat exactly on the measured host. Eevee and Cycles CPU also
repeated both colour passes exactly after removing variable PNG metadata.
Cycles Metal returned a different clay PNG in one repeat and preserved all
control hashes. The contact sheet uses the synthetic RGB frames. Rendered
line strips occupy one pixel about the original projected segment and can
differ from Three.js line samples at endpoints. At coincident surfaces the
camera-depth tie policy favours overlays, with at most 0.0001 m display offset.

Blender stays optional for this experiment and Studio v0 does not invoke it.
The evidence concerns renderer transport and alignment. The renderer
comparison and default choice are tracked in #73.

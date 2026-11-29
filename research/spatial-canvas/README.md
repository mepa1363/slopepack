# SlopePack Spatial Canvas R&D v2

[Decision and scorecard](../../docs/spatial-canvas-rd/decision-record.md) · [Acceptance gates](../../docs/spatial-canvas-rd/benchmark-results.md) · [Homeowner recording](editor/evidence/workflow.webm) · [Hybrid recording](hybrid/evidence/appearance.webm) · [Map handoff](map/evidence/map-to-native.webm)

## Open the editor

Use Node 24 and a WebGL2 browser. Run from the repository root. Installation downloads public packages. The actual prototype runs locally. The editor and the map share one origin through the editor's development proxy.

```sh
npm ci --prefix research/spatial-canvas/editor
npm ci --prefix research/spatial-canvas/map
npm ci --prefix research/spatial-canvas/hybrid
python3 research/spatial-canvas/serve.py
```

Open **http://127.0.0.1:4177/**. Pick Map to orient, then Site to draw. Release a closed stroke and choose Deck. The 3D editor, map, Excalidraw and tldraw use the same proposed revision. Board layout has a separate scale. MapLibre standalone comparison runs at **http://127.0.0.1:4178/context/**. The real Nose Hill placement study opens at **http://127.0.0.1:4177/park.html**. The standalone appearance, point-cloud and semantic review study opens at **http://127.0.0.1:4367/**. [Hybrid study](../../docs/spatial-canvas-rd/hybrid-reconstruction.md)

## Replay the evidence

Use a fresh temporary output directory for large reproducible render bundles. From the repository root, install the versions pinned by uv.lock and each npm lock. Python 3.12, GDAL CLI, verified WhiteboxTools 2.4.0 and Playwright Chromium are required for the original pack pipeline. The optional Blender wheel uses its own Python 3.13 environment. Measurements used an Apple M1 with 16 GiB unified memory. Node 24 includes the experimental WASI API.

```sh
uv sync --frozen
uv run python -m slopepack.wbt fetch
uv run playwright install chromium
npm ci --prefix viewer
npm run build --prefix viewer
npm run build:spatial --prefix viewer
PYTHONPATH=. uv run python research/spatial-canvas/field/baseline.py
uv run pytest -q tests/test_scene_contract.py tests/test_spatial_integrity.py tests/test_image_bakeoff.py tests/test_image_providers.py tests/test_image_experiments.py tests/test_render_three.py tests/viewer/test_viewer.py
npm test --prefix research/spatial-canvas/editor
uv run python research/spatial-canvas/editor/review_replay.py
uv run python research/spatial-canvas/editor/park_replay.py
npm run bench --prefix research/spatial-canvas/map
npm run bridge --prefix research/spatial-canvas/map
npm ci --prefix research/spatial-canvas/field/engines
npm run probe --prefix research/spatial-canvas/field/engines
node research/spatial-canvas/field/engines/import-surfaces.mjs
```

The map and editor browser replays require their local servers. The initial baseline run found the standalone Whitebox executable missing. This machine had a previously verified copy of the pinned binary and its WBT support directory in another checkout. After provisioning them locally, the targeted baseline suite completed. Open3D is an optional install. The no-spend managed-provider tests use synthetic transports. [Baseline log](evidence/baseline-tests.txt) · [Editor replay](editor/README.md) · [Map replay](../../docs/spatial-canvas-rd/map-context.md)

### Paired Three and Blender trials

```sh
rd=research/spatial-canvas
trial=$(mktemp -d)
uv run --with pillow==12.2.0 python "$rd/field/render_trials.py" "$trial/render"
uv venv --python 3.13 "$trial/bpy"
uv pip install --python "$trial/bpy/bin/python" bpy==5.3.0
"$trial/bpy/bin/python" "$rd/field/blender_replay.py" "$trial/render/moderate"
uv run --with pillow==12.2.0 python "$rd/field/compare_blender.py" "$trial/bpy/bin/python" "$trial/render"
uv run --with pillow==12.2.0 python "$rd/field/steep_recovery.py" "$trial/bpy/bin/python" "$trial/render"
```

For an actual Blender window, run the following with Blender 4.5 LTS. The harness opens a separate factory-startup process, simulates a snapped stroke, captures just the viewport and closes that instance. For manual authoring, import the generated site.glb, hide the proposed overlays and load blender_ink.py as an add-on. Search for Spatial Canvas Ink, draw a closed footprint, then invoke Spatial Canvas Level Deck. For an open terrain stroke use Spatial Canvas Ground Path. Its Geometry Nodes modifier builds a width-controlled ribbon on the verified planar test surface.

```sh
"$BLENDER_BIN" --factory-startup --disable-autoexec --enable-event-simulate --window-geometry 70 70 1060 700 --python "$rd/field/blender_viewport.py" -- "$trial/render/moderate"
```

### Terrain analysis and GeoAI

```sh
gh release download v0.7.4 -R opengeos/whitebox-wasm -p whitebox-cli-v0.7.4.wasm -D "$trial"
uv run python "$rd/field/terrain_trials.py" "$trial/whitebox-cli-v0.7.4.wasm"
git clone --filter=blob:none https://github.com/opengeos/geoai "$trial/geoai"
git -C "$trial/geoai" checkout --detach 74732c18f3c252e5512f306d3420f07f648b726b
PYTHONPATH="$trial/geoai/geoai-mcp-server/src" uv run --with mcp==1.22.0 --with python-dotenv==1.2.1 python "$rd/field/planner_trial.py"
node "$rd/field/planner_replay.mjs"
```

The terrain runner verifies the WASI binary SHA-256 before executing it. The GeoAI process calls only a local, read-only inspector on a fixed park raster. Model trials use their own environment. Fetching public weights requires disk and network, and sends no imagery to model services.

```sh
uv venv --python 3.12 "$trial/models"
uv pip install --python "$trial/models/bin/python" -r "$rd/field/model-requirements.txt"
PYTHONPATH="$trial/geoai" "$trial/models/bin/python" "$rd/field/trees.py"
"$trial/models/bin/python" "$rd/field/controlnet.py" "$trial/render" --precision fp16 --device mps --output "$trial/ai/local-ai"
"$trial/models/bin/python" "$rd/field/controlnet.py" "$trial/render" --precision fp32 --device cpu --sites registered-mesh registered-hybrid moderate --output "$trial/ai/local-ai-fp32"
"$trial/models/bin/python" "$rd/field/controlnet.py" "$trial/render" --precision fp32 --device cpu --sites flat moderate steep --cameras top oblique reverse eye --max-width 192 --output "$trial/ai/local-ai-grid"
```

Each model run requires a fresh output directory. Public model weights are the only network prerequisite for inference. Set HF_HUB_OFFLINE=1 once they are cached. The low-resolution grid is a separate trial from the 384 px comparisons. To reproduce the public park control, first complete the Aukerman reconstruction using the [hybrid setup](hybrid/README.md). Supply the resulting directory and its pycolmap environment to the first command below.

```sh
"$HYBRID_PYTHON" "$rd/field/park_conditioning.py" "$AUKERMAN_RECONSTRUCTION" "$trial/render"
"$trial/models/bin/python" "$rd/field/controlnet.py" "$trial/render" --precision fp32 --device cpu --sites park-photo park-sparse park-splat --cameras DSC00229 --max-width 192 --scales 0 --prompt "Aerial photograph of a public park with one small oval flower bed in the existing lawn, preserved trees and walking path, afternoon light." --output "$trial/ai/local-ai-park"
"$trial/models/bin/python" "$rd/field/assess_images.py" "$trial/render" --ledger-root "$trial/ai" --report-dir "$trial/reports"
```

To verify the exact published package from the repository root run `shasum -a 256 -c research/spatial-canvas/evidence/SHA256SUMS` **before** regenerating evidence. Some browser/Blender experiments refresh the committed observation files with new timings or object IDs. Published research assets retain their individual rights and attributions. [Rights register](../../docs/spatial-canvas-rd/dependency-decision-matrix.md)

## Frozen implementation revisions

| Scope | Local Git commit |
|---|---|
| Production baseline | `782b25a0f1975620107524ac8f241ec07ce012cc` |
| Geospatial drawing and context comparison | `0a498616e64a1a5cbae7272a09aacc8d217cbe52` |
| Browser ink, revision boards and homeowner replay | `adc6c214dc47fa69eb537dd7696d732437b5a753` |
| Extraction, point inspection and Gaussian reconstruction | `5d2ccf2e7ac53a06f097aa044a89238554bc9e7e` |
| Blender, image trials, Nose Hill placement and reviewed corrections | `bf04acc0c343dee90461c2b40c3d15887d9f9a18` |

Run `python3 research/spatial-canvas/field/verify_delivery.py` to check the numerical gate evidence. Run `git rev-parse experiment/spatial-canvas-v2` for the complete delivery commit, including reports, model outputs and checksums.

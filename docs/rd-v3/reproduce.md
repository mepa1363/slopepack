# Reproduce the v3 experiments

Run from the repository root on the experiment branch. Use a disposable checkout for new benchmark runs. Several runners replace their public raw timings and screenshots, and a new editing session produces new private-to-that-session object IDs. The verification target reads the included artifacts without regenerating them. Source hashes, camera identities, measured geometry and fallbacks can be checked independently of timing variation.

The measured machine was an arm64 MacBook Air with Apple M1, 16 GiB unified memory, macOS 27.2.1, Node 24, Python 3.12, uv, Google Chrome and Playwright Chromium. Install GDAL CLI, ffmpeg and those runtimes first. The optional discovery refresh also uses the GitHub CLI and its existing read access. Chrome GPU probes request ANGLE Metal. Some benchmark metadata collectors use macOS commands. An equivalent measurement on another OS needs its own hardware collector and backend settings. Package and source acquisition requires network access. Private property processing and model inference are local.

~~~sh
research/rd-v3/run.sh install
uv run --frozen python -m slopepack.wbt fetch
uv run --frozen python -m slopepack.grids fetch
research/rd-v3/run.sh baseline
research/rd-v3/run.sh verify
uv run --frozen --extra scan pytest -q
~~~

Whitebox requires the verified 2.4.0 executable and its accompanying support directory. This machine used a previously verified local copy when provisioning the second suite run. The two optional production Blender CLI tests require a separate Blender executable in `SLOPEPACK_BLENDER`. The v3 Blender comparison below uses the Python wheel. [Pipeline CI prerequisites](../../.github/workflows/ci.yml) · [Test outcomes](integration.md)

## Local prototypes and comparisons

| Command from the repository root | What it executes |
|---|---|
| `research/rd-v3/run.sh demo` | Starts or reuses the editor and map on loopback. Open http://127.0.0.1:4277/?study=v3 for the synthetic canvas. The map uses port 4178. Ctrl-C stops servers launched by this invocation. |
| `research/rd-v3/run.sh canvas` | Runs editor, branch, export, navigation, timing, touch and readiness replays. Add `--only journey` for the recording. [WS1 method and private replay](ws1-canvas/README.md) |
| `research/rd-v3/run.sh film` | Makes the annotated viewing copy from the public browser recording, inspection stills and matched Cycles image. [Walkthrough](evidence/canvas-walkthrough.mp4) |
| `research/rd-v3/run.sh reconstruction` | Rebuilds three synthetic clouds/meshes, evaluates public parks and runs pinned Calgary, Helsinki and Glens Falls probes. [Read-only point query, COPC, SamGeo, GeoAI and Whitebox commands](../../research/rd-v3/reconstruction/README.md) |
| `research/rd-v3/run.sh raster` | Renders three grades, six cameras, material tiers and faults, then summarizes three-repeat GPU and frame measurements. [Raster receipts and image hashes](ws3-rendering/evidence/render-results.json) |
| `research/rd-v3/run.sh upstream` | Starts pinned Slop New York with its pinned Three build, runs upstream tests and records initialization stages. Uses a temporary code cache or `RD_CACHE`. |
| `research/rd-v3/run.sh backends` | Runs the lightweight shared scene through six adapters and the original spatial export entry point. Run upstream first to populate the upstream dependency cache. See below for the matched PBR backends. |
| `research/rd-v3/run.sh solar` | Checks the nine independent NREL SPA comparisons via pvlib 0.13.1. |
| `research/rd-v3/run.sh verify` | Tests contracts and editor/source invariants. Checks 64 raster receipts, 12 textures, four material specifications, 72 matched tier images and renderer/export/control identities. |
| `uv run --frozen python research/rd-v3/upstream/inventory.py` | Refreshes discovery metadata for the public candidates. Upstream HEAD can advance. Experiment pins are recorded independently. |

For L4 and the same-asset 960 × 540 comparison, install Blender Python in a separate environment. Run the lightweight backend suite first. The authoring trial also regenerates the v2 analytical geometry in scratch space. Each invocation of the offline benchmark exports fresh per-camera glTF, binds the ENU sun in Blender, runs Cycles and Eevee, checks glTF Transform packing, compares the same PBR scene on both WebGPU adapters and writes the contact sheets.

~~~sh
trial=$(mktemp -d)
uv venv --python 3.13 "$trial/bpy"
export BPY_PYTHON="$trial/bpy/bin/python"
uv pip install --python "$BPY_PYTHON" bpy==5.3.0
research/rd-v3/run.sh authoring
research/rd-v3/run.sh offline
~~~

For local image experiments, use the pinned v2 model environment and the recorded checkpoints. Cache the permitted model files before offline inference. The public inputs are the synthetic yards. `controls` produces 12 complete camera/site inputs. `enhancement` writes a fresh six-run paired comparison and prints its output directory. [Model setup and retained larger grid](../../research/spatial-canvas/README.md) · [Weight versions and source rights](../spatial-canvas-rd/dependency-decision-matrix.md) · [Six-run result](evidence/local-enhancement/results.json) · [Three additional calls and offline four-camera analysis](evidence/multiview/README.md)

~~~sh
export RD_CONTROLS=$(mktemp -d)
research/rd-v3/run.sh controls
# Set MODEL_PYTHON to the interpreter prepared from field/model-requirements.txt.
research/rd-v3/run.sh enhancement
~~~

The residential replay needs a locally held, operator-selected archive and a fresh directory outside Git. The command, source checks and redacted receipt are in the WS1 report. Only the synthetic/public footage is distributed here. The form for a future blind study opens locally from the rendering directory with its adjacent images. [Private replay procedure](ws1-canvas/README.md) · [Rating form](ws3-rendering/rate.html)

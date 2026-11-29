#!/usr/bin/env bash
# Local R&D entry points. Benchmarks regenerate public evidence on the experiment branch.
set -euo pipefail
cd "$(dirname "$0")/../.."
rd=research/rd-v3
case "${1:-verify}" in
  install)
    uv sync --frozen --extra scan
    for package in viewer research/spatial-canvas/{editor,map,hybrid} "$rd/backends"; do
      npm ci --prefix "$package" --no-audit --no-fund
    done
    uv run --no-sync playwright install chromium
    ;;
  demo) exec "$rd/canvas/run.sh" --serve ;;
  verify)
    node "$rd/freeze.mjs" --check
    node --test "$rd/contract.test.mjs" "$rd"/reconstruction/*test.mjs research/spatial-canvas/editor/{engine.test.js,walk.test.mjs,property-support.test.mjs}
    node "$rd/rendering/verify.mjs"
    node "$rd/verify-evidence.mjs"
    ;;
  baseline)
    npm --prefix viewer run build
    npm --prefix viewer run build:spatial
    uv run --no-sync python "$rd/replay_baseline.py"
    ;;
  upstream) uv run --no-sync python "$rd/upstream/new_york.py" ;;
  film) exec uv run --with pillow==13.0.0 python "$rd/canvas/demo_film.py" ;;
  canvas) shift; exec "$rd/canvas/run.sh" "$@" ;;
  reconstruction)
    exec uv run --no-project --python 3.12 --with-requirements "$rd/reconstruction/requirements.txt" python "$rd/reconstruction/run.py" --forks
    ;;
  raster)
    uv run --script "$rd/rendering/capture.py"
    uv run --script "$rd/rendering/summarize.py"
    node "$rd/rendering/verify.mjs"
    ;;
  backends)
    uv run --no-sync python "$rd/backends/compare.py"
    exec uv run --no-sync python "$rd/backends/product.py"
    ;;
  solar) exec uv run --isolated --with pvlib==0.13.1 python "$rd/verify_sun.py" ;;
  authoring)
    : "${BPY_PYTHON:?Set BPY_PYTHON to the Python interpreter with bpy 5.3.0 installed}"
    scratch=$(mktemp -d)
    mkdir -p "$scratch/field" "$scratch/evidence"
    cp research/spatial-canvas/fixtures.json "$scratch/"
    cp research/spatial-canvas/field/{render_trials,blender_replay,blender_ink}.py "$scratch/field/"
    uv run --with pillow==12.2.0 python "$scratch/field/render_trials.py" "$scratch/render"
    "$BPY_PYTHON" "$scratch/field/blender_replay.py" "$scratch/render/moderate"
    cp "$scratch/evidence/blender.json" docs/rd-v3/evidence/baseline/blender-authoring.json
    ;;
  offline)
    : "${BPY_PYTHON:?Set BPY_PYTHON to the Python interpreter with bpy 5.3.0 installed}"
    scratch=$(mktemp -d)
    uv run --no-sync python "$rd/backends/export_appearance.py" "$scratch"
    "$BPY_PYTHON" "$rd/backends/offline.py" "$scratch" docs/rd-v3/evidence/offline
    node "$rd/backends/pack.mjs" "$scratch/moderate/eye-se.gltf"
    uv run --no-sync python "$rd/backends/compare.py" --appearance "$scratch"
    uv run --with pillow==13.0.0 python "$rd/backends/report.py" "$scratch"
    echo "Transport and source frames retained at $scratch"
    ;;
  controls)
    : "${RD_CONTROLS:?Set RD_CONTROLS to a scratch directory for public conditioning inputs}"
    exec uv run --with pillow==13.0.0 python "$rd/conditioning/capture.py" "$RD_CONTROLS"
    ;;
  enhancement)
    : "${MODEL_PYTHON:?Set MODEL_PYTHON to the local pinned v2 Diffusers environment}"
    : "${RD_CONTROLS:?Run the controls experiment first and set RD_CONTROLS to its directory}"
    model_dir=$(mktemp -d)
    HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 "$MODEL_PYTHON" research/spatial-canvas/field/controlnet.py "$RD_CONTROLS" \
      --sites moderate --cameras eye-se --precision fp32 --device cpu --max-width 384 --seeds 11 23 37 --scales 0 1 \
      --prompt 'Photograph of a Calgary yard with one small house, single rectangular cedar deck, gravel path, patio and one wooden bench. Keep the layout, viewpoint and all objects.' --output "$model_dir/results"
    # Keep each invocation's filtered and localized outputs together.
    uv run --with pillow==13.0.0 python "$rd/conditioning/assess.py" "$RD_CONTROLS" "$model_dir/results"
    echo "New model outputs, assessment and input passes at $model_dir/results"
    ;;
  *) echo 'Choose install, demo, verify, baseline, upstream, canvas, film, reconstruction, raster, backends, solar, authoring, offline, controls or enhancement.' >&2; exit 2 ;;
esac

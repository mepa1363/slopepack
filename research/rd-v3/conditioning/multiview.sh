#!/usr/bin/env bash
# Usage: MODEL_PYTHON=... RD_CONTROLS=... bash .../multiview.sh NEW_OUTPUT_DIR
set -euo pipefail
: "${MODEL_PYTHON:?Provide the local interpreter with the pinned diffusion environment}"
: "${RD_CONTROLS:?Provide the public v3 conditioning export root}"
root=$(git rev-parse --show-toplevel)
destination=${1:?Provide a new output directory for the model ledger and images}
prompt=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["prompt"])' "$root/docs/rd-v3/evidence/local-enhancement/results.json")
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 \
  "$MODEL_PYTHON" "$root/research/spatial-canvas/field/controlnet.py" "$RD_CONTROLS" \
  --sites moderate --cameras eye-sw eye-nw eye-ne --precision fp32 --device cpu \
  --max-width 384 --seeds 23 --scales 1 --prompt "$prompt" --output "$destination"

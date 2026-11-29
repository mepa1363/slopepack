#!/usr/bin/env bash
# CANVAS_URL may point to an existing loopback editor whose map proxy targets port 4178.
set -euo pipefail
cd "$(dirname "$0")/../../.."
pids=()
cleanup() { for pid in "${pids[@]:-}"; do if [[ -n "$pid" ]]; then kill "$pid" 2>/dev/null || true; fi; done; }
trap cleanup EXIT
if [[ -z "${CANVAS_URL:-}" ]]; then
  for spec in map:4178 editor:4277; do
    name="${spec%:*}"
    port="${spec#*:}"
    dir="research/spatial-canvas/$name"
    if ! curl -fsS -o /dev/null "http://127.0.0.1:$port/" 2>/dev/null; then
      (cd "$dir" && exec node node_modules/vite/bin/vite.js --host 127.0.0.1 --port "$port" --strictPort) >"${TMPDIR:-/tmp}/slopepack-v3-$name.log" 2>&1 &
      pids+=("$!")
      for ((i=0;i<100;i++)); do
        curl -fsS -o /dev/null "http://127.0.0.1:$port/" 2>/dev/null && break
        sleep .1
      done
    fi
    if [[ "$name" == map ]]; then title='SlopePack · Map study'; else title='SlopePack · Yard studies'; fi
    content=$(curl -fsSL "http://127.0.0.1:$port/")
    [[ "$content" == *"$title"* ]] || { echo "Port $port is serving a different application" >&2; exit 1; }
  done
fi
if [[ "${1:-}" == "--serve" ]]; then
  echo "Synthetic canvas at ${CANVAS_URL:-http://127.0.0.1:4277}/?study=v3"
  while curl -fsS -o /dev/null "${CANVAS_URL:-http://127.0.0.1:4277}/"; do sleep 5; done
  exit 1
fi
node --test research/spatial-canvas/editor/{engine.test.js,walk.test.mjs,property-support.test.mjs}
uv run --frozen python research/rd-v3/canvas/replay.py "$@"

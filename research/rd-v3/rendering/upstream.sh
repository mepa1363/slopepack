#!/usr/bin/env bash
# Reproduce the independent upstream checks without installing a city scene.
set -euo pipefail
workspace=$(mktemp -d)
trap 'rm -rf "$workspace"' EXIT
git clone --quiet --depth 1 --no-checkout --filter=blob:none https://github.com/martincollignon/copenhagen-twin "$workspace/cph"
git -C "$workspace/cph" fetch --quiet --depth=1 origin c230030b3e96ed1b1a2ed91b212666791552584b
git -C "$workspace/cph" checkout --quiet FETCH_HEAD -- js tests tools/perf/texture-memory-budget.json data/cph-geodata.json
(cd "$workspace/cph" && node --test tests/facade-layout.test.mjs tests/ground-field-cph.test.mjs tests/facade-style.test.mjs tests/texture-memory-budget.test.mjs)
git clone --quiet --depth 1 --no-checkout --filter=blob:none https://github.com/zz85/slop-singapore "$workspace/sg"
git -C "$workspace/sg" fetch --quiet --depth=1 origin 3b98b6765a658e7da241f11da569abb8b44d2822
git -C "$workspace/sg" checkout --quiet FETCH_HEAD -- js tests
(cd "$workspace/sg" && node --test tests/weather.test.cjs)

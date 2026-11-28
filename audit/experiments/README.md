# Replay and evidence guide

Run from a new temporary directory on a host with Node 24, GDAL CLI, uv, PROJ, Chromium and enough disk for generated rasters and render passes. All audit scripts are offline except the optional public-land acquisition. Use an empty output directory for each run. The input coordinates in the checked-in benchmark are synthetic. No external image key is needed.

## Baseline and engine tests

From the supplied repository, using a shell with the variables below:

```sh
AUDIT="$(pwd)/audit"
WORK="$(mktemp -d)"
RUN="$(mktemp -d)"
git archive 6a5d7c406593f9524a8841197a843784495a06d9 | tar -x -C "$WORK"
cd "$WORK"
uv sync --locked --extra scan
uv run python -m slopepack.wbt fetch
uv run python -m slopepack.grids fetch
uv run playwright install chromium
npm ci --prefix viewer
npm run build --prefix viewer
npm run build:spatial --prefix viewer
uv run pytest -q -ra
uv run python -m tests.spatial_benchmark --output "$WORK/generated-corpus"
uv run python -m tests.image_bakeoff --selection tests/fixtures/spatial/render-bakeoff/scorecard.json --output "$RUN/direct-plan"
```

The original audit reused the already installed pinned Whitebox binary and cached grids, verified by the production checks. For the supplied older SHA, the audit also built its own viewer and ran pytest on tests/test_golden_pack.py and tests/viewer/test_viewer.py in a separate archive. The current product source came from a Git archive of the fetched default branch. No application code was patched. The main and Studio tests are distinct. Pillow 13.0.0 is used only by audit scripts for boards, introduced with an ephemeral uv overlay. See [baseline](../evidence/baseline.json) for tool versions.

```sh
export PYTHONPATH="$WORK"
export PYTHONDONTWRITEBYTECODE=1
uv run --with pillow==13.0.0 python "$AUDIT/experiments/geometry.py" "$RUN/analytic"
uv run python "$AUDIT/experiments/browser.py" "$RUN/explorer"
uv run python "$AUDIT/experiments/cross_slope.py" "$RUN/cross-slope"
uv run --with pillow==13.0.0 python "$AUDIT/experiments/structured.py" "$WORK" "$RUN/proposals"
```

The analytical suite compares each triangle centroid with a predefined continuous surface. Its proposal search operates on an integer grid, inspects known obstacles and uses cell-centre cut/fill to rank placements. A “no feasible footprint on 1 m grid” result is limited to that search space; it is not a proof that all possible positions or rotations fail. A missing-source refusal is a result, not an empty successful design. The structured proposal run uses the fixed audit-authored JSON as the model response. It does not benchmark an automated reasoning provider.

For the renderer comparison set `SLOPEPACK_BLENDER` to a locally installed Blender 4.5.17 LTS executable. The original arm64 run used `--metal`. Omit that flag on a host without the tested Metal device.

```sh
uv run pytest -q -ra tests/test_render_blender.py
uv run python -m tests.render_bakeoff --output "$WORK/fresh-render" --blender "$SLOPEPACK_BLENDER" --metal
```

## Archived synthetic image evidence

The 72 previously paid attempts are in the operator’s archived C3 study. Set `ARCHIVE` to the directory containing `spatial-c3-fal-nano` and `spatial-c3-fal-gemini`. These read-only commands access those two synthetic study directories exclusively. The reviewer’s identity mapping, raw headers and keys are unnecessary. A clean clone has the public matrix and render fixtures, but not the paid image archive. All trial thumbnails, failures, returned-image hashes, request parameters and the decisive annotation are included in this audit. A full byte-for-byte image replay requires the original archive.

```sh
uv run python "$AUDIT/experiments/request_replay.py" "$ARCHIVE" > "$RUN/request-bindings.json"
uv run --with pillow==13.0.0 python "$AUDIT/experiments/provider_replay.py" "$ARCHIVE" "$RUN/provider"
uv run --with pillow==13.0.0 python "$AUDIT/experiments/appearance.py" "$ARCHIVE" "$RUN/appearance"
uv run --with pillow==13.0.0 python "$AUDIT/experiments/control_panels.py" "$WORK" "$ARCHIVE" "$RUN/controls"
```

To regenerate the executive board, place the cross-slope output under `$RUN/cross-slope` and the control panels under `$RUN/controls`, then run `decision_board.py "$ARCHIVE" "$RUN"` with the same Pillow overlay. Normal colours in the controls board are camera-space estimates from the axial-depth pass. Protected lines are dilated for **display only**. Measurements use the original pixel grid. The hybrid palette and region-paste experiments use archived images only. No new provider calls, retries or approvals are implied by these commands.

## Public terrain, residential pack and Studio

The public park’s original operator archive contains `spatial-a3-real/prepare.py` and `evaluate.py`. The audit copied those two scripts alone into an empty directory. With the pinned main environment and `PYTHONPATH="$WORK"`, execute the copied preparation followed by evaluation. The first performs a public Calgary park-boundary and NRCan DEM read; the second writes an `evaluation-*/evidence.json`. Publish only aggregate fields listed in [the audited result](../evidence/public-terrain.json). The original site-specific inputs and outputs stay local. The lineage and licensing are documented in [issue #70](https://github.com/mepa1363/slopepack/issues/70).

The optional `pack_transport.py /path/to/authorized/lot` compares a private base DEM and mask to its existing compressed pack in place and emits transport statistics only. It assumes a base pack; substitute the correct accepted surface explicitly for a fused project. No private inputs accompany this audit.

Local Studio was a source-only snapshot of the founder’s separate working copy, based on the commit and file hashes in [baseline.json](../evidence/baseline.json). Reproduction requires a matching source copy. Do not copy `.env`, lots, existing builds or the private project library. Copy `src`, `tests`, `viewer`, `docs`, `pyproject.toml`, `uv.lock` and `.python-version`, excluding caches, dependencies, archived evidence and build outputs. In the copy, install locked dependencies, the verified Whitebox binary/grids and Chromium as above; then run:

```sh
npm ci --prefix viewer
npm run build --prefix viewer
STUDIO_EVIDENCE_DIR="$RUN/studio" uv run pytest -q -ra tests/studio
PYTHONPATH="$PWD" uv run python "$AUDIT/experiments/studio_video.py" "$RUN/studio-video"
```

## Inspect the evidence

* [Founder decision board](../evidence/decision-board.jpg), [AI trials](../evidence/provider/trial-board.jpg), [every inference failure](../evidence/provider/failures.png), [hybrid/region-edit board](../evidence/appearance/approaches.jpg), [matched render engines](../evidence/rendering/matched-engines.png).
* [Structured proposal views](../evidence/proposals/proposal-views.jpg), [portable original/proposed assets](../evidence/proposals/synthetic-proposal.zip), [step discrepancy map](../evidence/geometry/two-level.png), [registered camera controls](../evidence/controls/controls.jpg).
* [Explorer recording](../evidence/explorer/explorer.webm), [Studio operator recording](../evidence/studio-video/operator.webm), [client recording](../evidence/studio-video/client-mobile.webm), [source data and limitations](../03-physical-world-reconstruction-audit.md).
* [Benchmark results](../benchmark-results.json) and [file digests](../evidence/SHA256SUMS). Timing, browser PNG encoding and GPU shading can differ across hosts; compare numerical metrics, scene revisions and control conventions before attributing a difference to a regression.

The full audit received a separate [technical review](../evidence/independent-review.md). Run `python3 "$AUDIT/experiments/verify_delivery.py" "$AUDIT"` to check the included reports, digests, trial records, linked evidence and portable geometry without the original worktrees.

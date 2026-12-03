# slopepack

A local browser studio and command-line pipeline that turn a Calgary residential address into a **slope-true site pack** for landscape, hardscape and retaining-wall contractors. The pack is a 3D browser viewer, a one-page PDF, a georeferenced DXF and the data behind them, and it checks the contractor's terrace options against real terrain.

Engine specification is in `docs/SPEC.md`. The homeowner Yard Designer is specified in `docs/YARD_DESIGNER_SPEC.md` (plan: `docs/YARD_DESIGNER_PLAN.md`, UI: `docs/YARD_DESIGNER_UI.md`, decisions: `docs/adr/0029-yard-designer-stack-and-budgets.md`); read those before changing it. Approved Studio scope, screen requirements and acceptance gates are in `docs/STUDIO_V0.md`. Read `docs/SPEC.md` and `docs/STUDIO_V0.md` before changing Studio.

## Priorities (in this order)

1. **Accuracy.** Every number is traceable and carries a stated uncertainty.
2. **Performance.** The viewer loads fast and stays smooth on a phone.
3. Everything else.

## Non-negotiable rules

- **Provenance on every number.** Each layer and each value in `checks.json` has a provenance record: source, method, date, status (`measured` | `user-confirmed` | `inferred` | `designed`) and `sigma_v_m`. A number without provenance is a bug.
- **Never mix vertical datums.** HRDEM is CGVD2013. Any input on a different datum is converted explicitly (PROJ + NRCan grids) or refused. `clip` must fail loudly on a mismatch.
- **No false precision.** Contour interval ≥ 2 × `sigma_v_m`. Interpolated cells (under buildings, under trees) are marked `inferred`. Volumes are always reported as value + low/high range.
- **Double precision, projected CRS.** Work in NAD83(CSRS) / UTM 11N (EPSG:2955). Only the viewer uses float32, relative to a local origin.
- **Phone scans are metric and gravity-aligned.** Scan fitting solves exactly 4 parameters (x, y, z, heading). Never add free scale or tilt.
- **Status is pass | fail | unknown.** When the data can't support a check, return `unknown` with a reason. Never guess a pass.

## Stack

- Python 3.12, `uv`, Typer (CLI), pydantic (schemas), rasterio/GDAL, pyproj, shapely, numpy/scipy, WhiteboxTools, Open3D (ICP, M4 only), ezdxf, Playwright (PDF).
- Viewer: `viewer/`, Vite + TypeScript + Three.js, built to a single `index.html` plus a binary sidecar. Yard Designer code lives in `viewer/src/yard/`; the HUD is Solid 2. Status of what is built and wired: `docs/YARD_DESIGNER_STATUS.md`.
- Yard Designer dependencies pre-approved by ADR 0029 (spec §10): `three@0.187.x` (via `three/webgpu` with WebGL 2 fallback; the default backend is set by the M0 bake-off, ADR 0029), `three-mesh-bvh` and `camera-controls` (lazy chunks, D16), `@three.ez/instanced-mesh` (installed, unused), `suncalc@2.1.4`, `manifold-3d` (lazy), `stats-gl` (dev only), and build-time only `@dgreenheck/ez-tree`, `@gltf-transform/cli`, `json-schema-to-typescript`, `datamodel-code-generator`. Spark 2 (`@sparkjsdev/spark`) is allowed for the M8 reality view only, as its own page (`viewer/reality.html`), never in a Studio chunk (ADR 0029 M8 D17). Anything else needs the owner's OK and a line in ADR 0029 in the same PR. The KTX-Software tools (`ktx`, `toktx`) are not yet approved.
- Yard assets: `viewer/scripts/assets/build.mjs` builds models into `assets/` and `assets/manifest.json`; `scripts/assets/placeholders.py` writes the placeholder textures. Only CC0 (OFL for fonts) with a licence, source and sha256 in the manifest; `tests/yard/test_assets_manifest.py` checks it. No asset is downloaded without the owner's OK.
- Viewer size is a gzip budget per chunk (initial and lazy), enforced in CI and changed only by editing ADR 0029. The budgets are in `viewer/bundle-budget.json` and checked by `tests/viewer/test_bundle_budget.py`; the old raw three.js ceiling is gone (M0-03).
- Tests: pytest, with synthetic fixtures that have exact answers. Lint and format with ruff. CI runs on GitHub Actions.

## Conventions

- One module per pipeline step in `src/slopepack/steps/`. Each step reads its inputs from the lot folder, writes its outputs there, and records input hashes in `project.lock` so unchanged steps are skipped.
- Data-source access lives in `src/slopepack/sources/` (HRDEM, City of Calgary, Township Canada). Steps never call the network directly.
- Unit tests never touch the network. Use recorded fixtures under `tests/fixtures/`.
- Type hints everywhere. Small functions. No silent `except`.
- Lot folders (`lots/`) and downloaded rasters are **gitignored**. Never commit real addresses, scans or tiles.
- Secrets come from environment variables (`TOWNSHIP_CANADA_API_KEY`). Never hard-code them.

## Working method

- One GitHub issue per PR. Write the test with an exact expected answer first, then the code.
- Before adding a dependency that isn't listed above, ask.
- For anything geodetic (CRS, datum, transforms), write down the assumption in `docs/adr/` and add a test that would catch it being wrong.
- When a data source behaves differently from the spec (dataset IDs, coverage, licences), stop and report it. Don't work around it silently.

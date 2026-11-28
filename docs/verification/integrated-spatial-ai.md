# Integrated spatial AI verification

The integration started at GitHub main `782b25a0f1975620107524ac8f241ec07ce012cc`.
The main CI run failed because the success fixture extended into a building’s
inferred-ground margin. The repair PR passed GitHub CI with 573 tests
passing and three skips. [Main CI](https://github.com/mepa1363/slopepack/actions/runs/46182424582) ·
[Fixture repair #108](https://github.com/mepa1363/slopepack/pull/108) ·
[Repair CI](https://github.com/mepa1363/slopepack/actions/runs/46184414035)

The original working tree was compared using a temporary Git index. Its
tracked and untracked Studio files matched snapshot `6516cc4`. The
integration worktree reused the Studio and its subsequent parcel and
federal observation inspection changes. Main already contained the engine
changes from #102, #103, #105 and #106. All 82 present audit checksum
entries and 79 present research checksum entries matched. The public
baseline omits 21 audit entries and eight research entries. The original
audit and research trees are unchanged.

## Milestone evidence

| Milestone | Evidence and remaining work |
| --- | --- |
| M1 · Safe shared geometry | Studio, CLI findings and manual publishers share the grading constraint checks. The tests cover a 6 m² overrun, valid protected cutouts, internal unsupported terrain and a corrected delivery. The exploration compiler and package refuse the 1 m² protected overlap and −0.80 m clearance. Complete Studio Explore authoring and delivery, protected amendments across every entry point and the in-product section through the actual deck minimum before certification. [#97](https://github.com/mepa1363/slopepack/issues/97) |
| M2 · Residential digital twin | The private candidate’s cached terrain, parcel and roofline replayed through clip, derive, portable scene compilation, packaging and Studio. Two local replays produced matching scene JSON and GLB and all seven render passes. A city-wide federal catalogue query was filtered locally. The selected project supplied DTM and DSM clips with complete paired coverage in the output grid. Municipal and federal terrain were compared on collocated measured cells. Field controls, COPC and municipal object acquisition, accepted identity and discontinuity-aware terrain are open. The automatic coverage rate, manual capture effort and absolute error are pending the frozen field inventory and measurements. [Field worksheet](../residential-field-session.md) |
| M3 · Professional deterministic views | Preliminary existing-condition plan and 3D views, a screen recording and 960 × 640 technical render remain in the private lot folder. The professional-quality gate requires the measured features, a manually authored alternative and professional review. [#78](https://github.com/mepa1363/slopepack/issues/78) · [#107](https://github.com/mepa1363/slopepack/issues/107) |
| M4 · Structured design | The object uses and customer brief are pending. Bounded reasoning-model operations and distinct validated alternatives remain open. [#80](https://github.com/mepa1363/slopepack/issues/80) · [#81](https://github.com/mepa1363/slopepack/issues/81) |
| M5 · Integrated Studio | Studio supports inspection, projected draft editing, comparison and manual publication. Revisioned physical corrections, integrated Explore export and the full verified residential workflow remain open. [#78](https://github.com/mepa1363/slopepack/issues/78) |

## Reproduce locally

```sh
uv sync --locked --extra scan
npm ci --prefix viewer
npm run build --prefix viewer
npm run build:spatial --prefix viewer
uv run ruff check .
uv run ruff format --check .
STUDIO_EVIDENCE_DIR=/tmp/slopepack-evidence uv run pytest -q \
  tests/studio tests/test_spatial_integrity.py tests/test_golden_pack.py \
  tests/test_scene_compile.py tests/test_surface_observations.py
```

Follow the [Studio setup](../STUDIO_SETUP.md) for GDAL, WhiteboxTools, datum
grids and Chromium. The municipal replay used cached local inputs. Federal acquisition used
public project metadata and bounded raster reads. Both variants, the source
comparison, captures, reference controls and technical renders stay outside Git.

## Local checks

The scoped run passed 45 Studio unit, resolve and check provenance tests.
Four spatial integrity cases passed for the parcel, deck and measured
support guards. The Studio browser run confirmed the exact parcel overlay,
reopened the corrected delivery GeoPackage, and localized inferred ground
in a subsequent rejected draft. A separate browser run verified the full
manual design journey through comparison, desktop and mobile delivery, and
field checkpoint calibration. TypeScript, the viewer and Studio builds,
the deterministic renderer build, Ruff and the formatting check passed.

The overall product remains **not certified**. The historical verdict
and its evidence retain their original scope. Deterministic visualization
is the baseline for the current work. [Audit verdict](../../audit/15-certification-verdict.md) ·
[Visualization decision](../adr/0018-deterministic-residential-visualization.md)

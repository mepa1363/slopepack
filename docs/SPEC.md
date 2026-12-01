# slopepack v0: spec

Status: v0. Owner: Ebi. This document records the engine contracts. [SlopePack Studio v0](STUDIO_V0.md) governs the approved local authoring scope and its release gates.

## 1. Purpose and scope

v0 turns one Calgary property into a slope-true site pack. Studio provides local visual authoring through a desktop browser. The target is three hours of human effort per lot, to be measured in contractor pilots. Accuracy comes first, performance second.

- **In:** an address or parcel ID, optional terrain-aware alternatives (committed to `options.gpkg`), and an optional spring field scan with checkpoints.
- **Out:** `pack/` with `index.html` (3D viewer), `sheet.pdf`, `site.dxf` and `data/`.
- **Rule:** every number carries its source, method, date, status (`measured`, `user-confirmed`, `inferred`, `designed`) and a vertical ±.

**Deferred:** hosted authoring, self-serve ordering, payments, AI-proposed layouts, homeowner capture, and legal survey deliverables.

## 2. Architecture

Studio calls the existing Python steps from a loopback-only service and writes accepted previews, revisioned drafts and immutable local deliveries. The CLI and portable viewer remain supported. See the [Studio setup and runbook](STUDIO_SETUP.md).

```
 inputs/                     sources/ (network, cached in raw/)
 ───────                     ──────────────────────────────────
 address / parcel id ─┐      City of Calgary open data: address points, parcels, building footprints
 options.gpkg ────────┤      HRDEM (NRCan CanElevation) DTM 1 m via STAC
 scan + checkpoints ──┘      City 20 cm DEM tile (manual file, paid lots only)
        │                    Township Canada API: DLS section for the parcel
        ▼                                 │
 ┌──────────────────────────────────────────────────────────────┐
 │ resolve → dem → clip → [fuse] → derive → check → package      │
 │  site.json  raw/dem  dem.tif  dem_fused  terrain.gpkg          │
 │                                           checks.json  pack/   │
 │ qa: compares any surface against checkpoints or another DEM    │
 └──────────────────────────────────────────────────────────────┘
        │
        ▼
 pack/index.html · sheet.pdf · site.dxf · data/   →  S3 + CloudFront signed link (manual in v0)
```

## 3. Repo layout

```
slopepack/
  pyproject.toml
  src/slopepack/
    cli.py              Typer app, one sub-command per step
    project.py          project.yaml model, paths, project.lock hashing
    provenance.py       Provenance model, attach/validate helpers
    geodesy.py          CRS constants, vertical-datum guard, transforms
    sources/
      calgary.py        address → parcel, footprint (City open data)
      hrdem.py          STAC search + windowed download
      township.py       DLS section via Township Canada API
    steps/
      resolve.py  dem.py  clip.py  fuse.py  derive.py  check.py  package.py  qa.py  ground_qa.py
    rules/calgary.yaml
  viewer/               Vite + TS + Three.js → portable viewer and Studio entry
  tests/
    synthetic/          exact-answer surfaces and options
    fixtures/           recorded API responses, tiny rasters
  docs/
    SPEC.md
    adr/                one file per geodetic or data-source decision
  lots/                 gitignored: one folder per real lot
```

## 4. Commands

`slopepack run` chains every step. Each step reads the previous step's files and reruns only when its inputs change (hashes in `project.lock`).

| Command | What it does | Key flags | Writes |
| --- | --- | --- | --- |
| `studio` | Opens the Studio browser app and project library | `--root`, `--port`, `--no-open` | Project-scoped `.studio/` metadata and existing lot inputs/outputs |
| `init <address>` | Creates the lot folder | `--name lot-001` | `project.yaml` |
| `resolve` | Address → parcel polygon, building footprint, DLS section, working CRS | `--parcel-id` override | `work/site.json` |
| `dem` | Finds and downloads DEM tiles covering parcel + buffer | `--source hrdem` or `--source city20 --file <tile>`; `--check` only reports coverage and year | `raw/dem/`, `work/dem_sources.json` |
| `clip` | Mosaics, reprojects to EPSG:2955, enforces one vertical datum, clips to parcel + 5 m, masks footprint as `inferred` | `--buffer 5` | `work/dem.tif` + provenance sidecar |
| `fuse` | Fits a phone scan to DEM + footprint (4 parameters), merges it, reports checkpoint errors | `--scan`, `--checkpoints`, `--gps lat,lon` | `work/scan_fit.json`, `work/dem_fused.tif` |
| `derive` | Contours, slope, aspect, flow, spot elevations | `--interval auto` | `work/terrain.gpkg` (vector layers), `work/slope_pct.tif`, `work/aspect_deg.tif`, `work/flow_*.tif` |
| `check` | Runs the rule pack on each option | `--options`, `--rules` | `work/checks.json` |
| `package` | Viewer, PDF, DXF, data folder | `--no-pdf`, `--no-scan-mesh` | `pack/` |
| `qa` | Compares a surface with checkpoints or a second DEM | `--against <csv or tif>` | `work/qa.json` |
| `ground-qa` | Compares the federal DTM with the accepted City ground on bare cells only; reports the median offset, a robust spread and the cell count | `--surfaces <bundle from slopepack surfaces>` | `work/ground_qa.json` |
| `run` | All of the above; skips `fuse` without a scan | any of the above; `--until <step>` stops after that step | `pack/` |

The separate Spatial AI R&D command `scene` exports a read-only portable scene
from a prepared lot. See [ADR 0015](adr/0015-portable-spatial-scene.md).

## 5. Data sources (verify each; record decisions in `docs/adr/`)

- **HRDEM, CanElevation Series (NRCan).** DTM at 1 m (or 2 m) from airborne LiDAR in southern Canada. Heights are CGVD2013. Data is acquired by project and projects are not edge-matched. Access via a STAC API and GeoTIFF downloads. Record: https://app.geo.ca/en-ca/map-browser/record/957782bf-847c-4644-a757-e383c0057995. Discover the STAC endpoint and collection IDs from that record; don't hard-code guesses. Licence: Open Government Licence – Canada (confirm and record it in the ADR).
- **City of Calgary open data (data.calgary.ca, Socrata).** Find the address, parcel and building-footprint datasets through the Socrata catalog API. Record dataset IDs, native CRS (likely Alberta 3TM 114°W; confirm the EPSG code) and whether footprints are rooflines or foundations.
- **City 20 cm DEM.** Bought per DLS section through City Online ($250). Provided as a local file. Confirm its CRS and vertical datum before the first use.
- **Township Canada API.** DLS section for the parcel centroid (`TOWNSHIP_CANADA_API_KEY`). Used to know which City tile to buy.

## 6. Data contracts

### project.yaml

```yaml
name: lot-001
address: "<street address>"
crs: EPSG:2955
vdatum: CGVD2013
dem:
  source: hrdem        # hrdem | city20
  buffer_m: 5
rules: rules/calgary.yaml
```

### Provenance record

```json
{"source": "HRDEM DTM 1 m", "project": "<NRCan project>", "acquired": "<year>",
 "method": "clip, bilinear", "status": "measured",
 "sigma_v_m": 0.15, "sigma_from": "assumed",
 "crs": "EPSG:2955", "vdatum": "CGVD2013"}
```

`sigma_from` is `assumed` until `qa` measures it, then `measured`.

### options.gpkg (validated engine input)

| Layer | Geometry | Fields |
| --- | --- | --- |
| `terraces` | Polygon or MultiPolygon | `option` (A/B/C), `level_m` (finished grade, CGVD2013, absolute), `surface` (lawn, patio, bed) |
| `walls` | LineString (single-part MultiLineString accepted) | `option`, `type` (block, boulder, timber); height is derived, not entered (an entered `height_m` is ignored with a warning) |
| `keep` | Polygon or MultiPolygon | `kind` (house, deck, tree, other): areas not to touch |

Studio writes this GeoPackage from a validated projected draft. The CLI supports GeoPackages authored externally. Rules enforced by the loader (`slopepack.options`): EPSG:2955 only (never reprojected), 2D only (no Z), valid non-empty geometry, same-option terraces overlap by at most 0.01 m2, walls are at least 0.25 m long and lie within 0.25 m of a terrace boundary of their own option, `terraces` has at least one feature. An open QGIS project with unsaved edits (a non-empty `-wal` file) is refused. Layer and column names match case-insensitively. All problems are reported together with layer and fid.

### Homeowner track additions (P1a and P1b built; the rest planned, P2: not built)

The `structures` entry below is built and tested (P1a backend, P1b viewer and eave confirmation). The other entries describe planned contracts so later work has one place to look; nothing in them is implemented or tested yet. Do not rely on them. See [ADR 0022](adr/0022-house-and-tree-heights.md) and [ADR 0023](adr/0023-design-objects-schema.md).

- **`objects` layer in `options.gpkg` (planned, P2).** Polygon, or line for `fence`. Fields: `option` (A/B/C), `kind` (`deck`, `pergola`, `fire_pit`, `planting`, `fence`), `heading_deg`, per-kind numbers, and status `designed`. The loader keeps the existing rules (EPSG:2955, 2D, valid, non-empty).
- **`structures` section in `pack.json` (built, P1a, backend only).** Present when the package step is given an observation bundle (`slopepack surfaces`, or Studio's build when the catalogue offers a DSM). Heights are above the lot's accepted ground, never absolute: the 3D top of a house is the accepted ground plus the height. The bundle is a DSM minus DTM difference of one federal pair, taken on the native grid, so no vertical datum is mixed and a shared bias cancels. A City 20 cm ground can take it (`mode: height-over-ground`); the latest HRDEM project whose DTM and DSM both cover the whole parcel plus buffer is chosen.
  - `buildings`: one per footprint, `footprint` (index into `layers.footprints`), `lower_roof_m` (p25 of native cells inside the footprint), `upper_roof_m` (p95), `median_m` and `max_m` (context only), `sigma_v_m`, `cells`, `missing_cells`, `basis`, `prov`. A footprint with under 90 % of its cells covered gets status `unknown` with a reason and no numbers.
  - `trees`: local maxima of height at least 2 m, at least 1 m from a footprint, on the parcel plus a 2 m margin (`TREE_PARCEL_BUFFER_M`, assumed) and on a cell of the accepted ground that has data. A peak is the highest cell in a square window of 5 by 5 native cells (a 2 m half-width, Chebyshev); a peak whose window reaches the raster edge or a cell without data is dropped, because its crown may be cut. Neighbours' roofs are excluded only by the parcel area: the City footprints of the surrounding window are not available offline, so a neighbour's crown overhanging the margin can still appear. Each has local `x`, `y`, `height_m`, `crown_radius_m` (cells at least half the peak height, nearest to that peak, within 6 m), `sigma_v_m`. They are candidates for the user to confirm or remove.
  - `fences`: always `[]` for now (no source).
  - `sigma_v_m = sqrt(2) x vertical_accuracy_m + 0.5 x cell_m`. The 0.5 is `EDGE_MIXING_PITCH`, assumed (a 6:12 roof pitch over one straddling cell), so `sigma_from` is `assumed`. It is an open owner decision.
  - Provenance keys `structures.building` and `structures.tree`: status `inferred`, source, project, acquisition date, method (which states the datum-free difference and the accuracy source).
  - `vertical_accuracy_m` is `null` unless a figure is recorded for the project in `sources/hrdem.py` (`PROJECT_VERTICAL_ACCURACY_M`, empty today) or passed with `--vertical-accuracy-m` and `--vertical-accuracy-source`. NRCan publishes it per project in the project metadata geodatabase, which the download host refuses to automated clients; the STAC catalogue has no figure. With a null accuracy, or native rasters that cannot be used (not on one grid), the section has `status: unknown` and a reason, holds no buildings or trees, and no provenance record is written. The schema enforces that. A bundle taken with a different accuracy from the one now in force is refused (CLI) or taken again (Studio).
  - `acquired` is the pair's date; `ground_acquired` is the accepted ground's. `stale: true` and a `note` when the ground is from a later year than the heights.
  - In `height-over-ground` mode the pack carries no `observations` receipt and no `observed_*` buffers (the viewer's paired-surface layers assume the federal DTM is the ground); `structures` carries the project, date and accuracy instead. HRDEM-ground packs keep them.
  - `buildings[].eave` (P1b): present only after the homeowner confirmed an eave height. `value_m`, `sigma_v_m` (the named constant `USER_EAVE_SIGMA_M` = 0.1 m, assumed for a careful reading, not measured), `status: user-confirmed`, `confirmed` (date), `estimate_m` (the inferred p25 it replaces, kept beside it) and `prov: structures.eave`. The provenance record `structures.eave` has status `user-confirmed`, `sigma_from: assumed` and the confirmation date. The screen shows it instead of the lower roof (p25), which is not the eave; the estimate stays in the record (`estimate_m`). The stored value is in the lot folder (`eave.json`), keyed by a footprint fingerprint (`buildings[].fingerprint`: a hash of the footprint's area and centroid in EPSG:2955, rounded to 0.1 m, assumed stable between City calls), not by list position, so a reordered footprint list cannot move a confirmation to another building. It is an input of the package step and is range-checked on write and on read (`MIN_EAVE_M` 1.5 to `MAX_EAVE_M` 15; a damaged file raises ValueError). A confirmation that matches no building with an estimate, or any when heights are unknown, is listed in `structures.unapplied_eaves` and named in `structures.note`, never dropped or moved.
  - **Studio endpoint (P1b):** `PUT /api/v1/projects/<id>/eave` with `{expected_revision, footprint, height_m}` (`height_m: null` clears it) starts a job of kind `eave`. Setting a height is refused with code `no_heights` when the footprint has no inferred estimate (including when structures are `unknown`). `height_m: null` clears: with a `footprint` that building's confirmation, with no footprint every stored one (so a stale confirmation can always be removed). Other refusals: `fused_surface` (scan-refined terrain is active) and `no_preview` (no site preview yet). A set or clear rebuilds the preview inside a rollback transaction (`eave.json` is in `ENGINE_FILES`) and bumps the project revision.
  - **Viewer (P1b):** `viewer/src/studio/massing.ts` draws the house (walls to the lower-roof or confirmed eave height, a schematic roof block up to the upper-roof height, no claim of roof shape), instanced tree crowns and fence ribbons, in code only. Estimates are translucent and hatched with a text label (value, sigma, acquisition date); a confirmed eave is solid. With `unknown` structures only the footprint outline and the reason are drawn. Toggles: House, Trees, Fences (3D only). Fences are `[]` today and the code path is covered by a synthetic test. Walls and roof are separate meshes: a confirmed eave makes only the walls solid; the roof stays hatched. The house label and legend say "roof shape schematic". Tree labels give the height with sigma and say the crown size is not measured. `fences[]` entries carry `sigma_v_m` and `dated`, both required for a `user-confirmed` fence. Not built: confirm or remove for trees, edge sigma measurement, a source for fences.
- **`ground-qa` (built).** `slopepack ground-qa --surfaces <bundle>` writes `work/ground_qa.json`: the median of (federal DTM minus accepted City ground) on bare ground only, the robust spread (1.4826 x MAD), the cell count and a provenance record (status `measured`, `sigma_v_m` null with the reason). It is not `qa --against` because `qa` compares the accepted surface with a reference the user supplies, while `ground-qa` takes the federal bundle from the pipeline, restricts the comparison to bare cells and records a measured accuracy of its own. It is a measurement only: it changes no pack number and does not replace `PROJECT_VERTICAL_ACCURACY_M`. `unknown` with a reason and no numbers when there is no bundle, the ground is not a City 20 cm DEM recorded as converted from CGVD28, or fewer than 30 bare cells remain. See [ADR 0028](adr/0028-ground-accuracy-qa.md).
- **New rule entries (planned, P2).** `deck.min_setback_m`, `deck.rail_height_m`, `pergola.max_height_m`, `fire_pit.min_clearance_to_house_m` and `fire_pit.min_clearance_to_fence_m`. All are PLACEHOLDER until the owner confirms them. A check that depends on one returns `unknown`.
- **Deck clearance (planned, P2).** The ADR 0014 clearance logic ported to Python checks. The check returns pass, fail or unknown, with a reason.

### rules/calgary.yaml

```yaml
retaining_wall:
  permit_height_m: 1.2     # City: permit when retaining 1.2 m or more of soil
  combine_within_m: 1.0    # walls and garden boxes within 1 m count together
foundation_drainage:
  zone_m: 2.0              # PLACEHOLDER: confirm with City lot-grading guidance
  min_slope_pct: 5         # PLACEHOLDER: confirm
takeoff:
  block_course_m: 0.15     # default, confirm with a contractor
  base_depth_m: 0.15       # default, confirm with a contractor
  drain_zone_m: 0.3        # default, confirm with a contractor
```

### checks.json (one entry per option)

```json
{"option": "B",
 "cut_m3": {"value": 8.1, "low": 6.0, "high": 10.3},
 "fill_m3": {"value": 10.2, "low": 8.0, "high": 12.5},
 "walls": [{"id": "B-1", "max_height_m": 1.42, "combined_with": [], "permit": true,
            "reason": "retains 1.42 m; threshold 1.2 m"}],
 "drainage": {"status": "unknown", "reason": "grade under the deck is inferred"},
 "takeoff": {"block_courses": 10, "base_gravel_m3": 0.9, "backfill_m3": 2.6},
 "provenance": ["dem", "options"]}
```

### pack.json (viewer input)

Local origin (E, N, H in EPSG:2955 / CGVD2013), terrain heightfield (binary), optional scan GLB, vector layers (contours, flow, parcel, footprint, walls, terraces), options, checks, provenance.

## 7. Algorithms

**Reference frames.** Calgary sits at the east edge of UTM zone 11; the scale factor there is about 1.0001, under 1 cm across a 40 m lot. Reproject City data from its native CRS. Convert vertical datums explicitly or refuse.

**DEM handling.** Bilinear resampling. Mask the building footprint and mark those cells `inferred`. Contour interval = the smallest of {0.1, 0.25, 0.5, 1.0} m that is ≥ 2 × `sigma_v_m` of the source under it.

**Scan fit (M4).**
1. Load the mesh or points. ARKit output is metric, gravity-aligned and Y-up; convert to Z-up.
2. Rough placement: GPS from metadata or a click. For heading, search 0–360° in 1° steps for the best overlap of the scan's vertical planes with the footprint edges.
3. Point-to-plane ICP with a Huber loss, solving only x, y, z and heading. Targets: DEM cells on hard surfaces plus the footprint's wall planes.
4. Report the transform, RMS and per-checkpoint errors. Over 10 cm → manual point-pair alignment.
5. Merge: lowest point per 0.1 m cell inside the scan footprint, feathered 1 m into the DEM, plus a source-mask raster.

**Derivatives.** Slope (%), aspect, D-infinity flow direction and accumulation (WhiteboxTools), GDAL contours, spot elevations at parcel corners, house corners and the high and low points.

**Check engine.**
- Design surface = existing surface, replaced inside each terrace polygon by its `level_m`.
- Wall height = the largest step between the two sides, sampled every 0.25 m along the wall. Where a terrace meets untouched ground, that side is the existing grade.
- Combined rule: walls whose `combine_within_m` buffers touch are summed; a combined height ≥ `permit_height_m` flags both.
- Cut = Σ max(existing − design, 0) × cell area; fill is the reverse. Bank volumes, no swell or compaction factor.
- Drainage: inside `zone_m` of the footprint, design grade must fall away at ≥ `min_slope_pct`. Each check returns pass, fail or unknown.

**Volume uncertainty.** Superseded by docs/adr/0007: the systematic offset is applied as a shift of the whole surface (so it stays correct where the level crosses the ground), the random part uses a correlation length instead of independent cells, and independent sources add in quadrature. The low–high range is about value ± 2σ_V.

## 8. Outputs and performance

- **index.html**: tabs 3D, Plan, Section, Data; option switcher with comparison table and permit flags; layer toggles; click a point to see elevation ± source. Geometry is relative to a local origin at the parcel centroid. Terrain is one heightfield; the scan is a meshopt-compressed GLB of ≤ 200k triangles.
- **sheet.pdf**: the HTML print layout through headless Chromium (Playwright), letter landscape.
- **site.dxf**: real project coordinates; layers `EXIST_CONTOUR` (index contours heavier, inferred dashed), `SPOT_ELEV`, `PARCEL`, `FOOTPRINT`, `KEEP`, `OPT_<X>_TERRACE`, `OPT_<X>_WALL`. Wall labels come from checks.json; sources, sigma and contour interval are in the header custom variables.
- **data/**: GeoJSON (EPSG:4326), GeoPackage (EPSG:2955), CSV of spot elevations and checks.

| Target | Without scan | With scan |
| --- | --- | --- |
| `slopepack run` time | ≤ 2 min | ≤ 10 min |
| Pack size | ≤ 2 MB | ≤ 15 MB |
| First render, mid laptop | ≤ 2 s | ≤ 3 s |
| First render, recent phone | ≤ 3 s | ≤ 5 s |
| Orbit, laptop / phone | 60 / 30 fps | 60 / 30 fps |

## 9. Tests

| Test | How | Passes when |
| --- | --- | --- |
| Flat terrace on a plane | Known-slope DEM, one terrace at a known level | Cut and fill within 1% of the exact volume |
| Single tall wall | Two terraces with a 1.3 m step | Permit flagged |
| Combined walls | 0.6 + 0.6 m walls 0.8 m apart, then 1.2 m apart | Flagged at 0.8 m, not at 1.2 m |
| Datum guard | CGVD28 + CGVD2013 inputs without conversion | `clip` refuses |
| Scan-fit recovery | Known random x, y, z, heading offset applied to a real scan | Recovered within 2 cm and 0.2° |
| Checkpoints, lot-001 | Fused surface vs level/tape checkpoints | ≤ 10 cm at 95% |
| HRDEM vs City 20 cm, lot-001 | Difference on hard surfaces | Mean and RMS reported; they set `sigma_v_m` |
| Provenance coverage | Schema check on `checks.json` | Every number has provenance |
| Viewer performance | Automated load + FPS on the lot-001 pack | Meets section 8 |
| Golden pack | lot-001 outputs hashed per release | Changes reviewed before release |

## 10. Milestones and issues

Each bullet is one GitHub issue. Acceptance criteria in brackets.

### M0: resolve + DEM (Dec 1–7). Gate: lot-001 DEM clipped, datum recorded.

1. **Scaffold.** uv project, Typer CLI with stub sub-commands, ruff, pytest, GitHub Actions, `.gitignore` for `lots/` and rasters. [CI green; `slopepack --help` lists all commands]
2. **Project model.** `project.yaml` pydantic model, lot-folder paths, `project.lock` hashing and skip logic. [unit tests for skip/rerun]
3. **Provenance + geodesy.** Provenance model and validator; EPSG:2955 helpers; vertical-datum guard. [datum-guard test refuses a mixed input]
4. **Data-source discovery (ADR).** Find and record the HRDEM STAC endpoint and collection, the City dataset IDs, native CRS, licences, and whether footprints are rooflines. [`docs/adr/0001-data-sources.md`; recorded fixtures]
5. **resolve.** Address → parcel polygon + footprint (City), DLS section (Township Canada). [works on lot-001; fixture-based test]
6. **dem --source hrdem.** STAC search on parcel bbox + buffer, windowed download, `dem_sources.json` with project and year; `--check` mode. [lot-001 coverage and year reported]
7. **clip.** Mosaic, reproject, clip to parcel + 5 m, mask footprint as `inferred`, provenance sidecar. [synthetic test: known raster in, exact clip out]

### M1: terrain + viewer (Dec 8–14). Gate: you recognise your yard.

8. **derive.** Contours (interval rule), slope, aspect, D-inf flow, spot elevations → `terrain.gpkg`.
9. **pack.json writer** with local origin and binary heightfield.
10. **viewer v0.** 3D, Plan, Section tabs; contours and flow layers; click-for-elevation with provenance. [meets section 8 perf targets on lot-001]

### M2: options + checks (Dec 15–21). Gate: all synthetic tests pass.

11. **Synthetic test suite** from section 9 (written before the engine).
12. **options.gpkg loader** with schema validation.
13. **Check engine**: design surface, wall heights, combined rule, cut/fill with uncertainty, drainage, takeoff → `checks.json`.
14. **Viewer: options.** A/B/C switcher, comparison table, permit flags, section view of design vs existing.

### M3: package + first demo (Jan 5–18). Gate: DXF lands georeferenced in CAD.

15. **site.dxf** with ezdxf. [opens in QGIS/SketchUp at the right location]
16. **sheet.pdf** via Playwright from the print layout.
17. **package + run** end to end; `data/` exports; golden-pack test.

### M4: spring fusion (Apr–May). Gate: checkpoints ≤ 10 cm (95%).

18. **qa** against checkpoints CSV and against a second DEM.
19. **fuse**: 4-parameter fit, merge, source mask, recovery test.
20. **Viewer: manual alignment** by 3+ point pairs with residuals shown.

### M5–M9: local Studio

The [MVP definition](MVP.md) sets the three release gates and lists what is frozen.

M5 adds project creation, jobs and site inspection. M6 adds projected design drafts and recalculation. M7 adds comparison, M8 adds delivery and capture, and M9 applies the software, field and commercial gates. See the [approved milestone sequence](STUDIO_V0.md#11-implementation-sequence-and-pr-gates) and the [verification report](verification/STUDIO_V0_REPORT.md).

## 11. Open items

- Does HRDEM cover lot-001, and from which year?
- Are City footprints rooflines or foundations?
- City 20 cm data: EPSG code and vertical datum.
- Foundation-drainage zone and minimum slope from the City's lot-grading guidance.
- Block, base and drain-zone defaults from a contractor.
- A second hillside test lot.

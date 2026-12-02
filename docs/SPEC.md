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

### Homeowner track additions (P1a, P1b and P2 built; the rest planned)

The `structures` entry below is built and tested (P1a backend, P1b viewer and eave confirmation). The other entries describe planned contracts so later work has one place to look; nothing in them is implemented or tested yet. Do not rely on them. See [ADR 0022](adr/0022-house-and-tree-heights.md) and [ADR 0023](adr/0023-design-objects-schema.md).

- **`objects` layer in `options.gpkg` (built, P2).** One layer holding polygons (deck, pergola, fire pit, planting) and lines (fence), so it has no single geometry type (`ogrinfo` lists it without one). Columns: `kind` (`deck`, `pergola`, `fire_pit`, `planting`, `fence`), `option` (A/B/C), `heading_deg` (the long side, degrees clockwise from north, 0 up to 360), `params` (JSON text), `status` (`designed`), `provenance` (JSON text) and `studio_id`. `params` holds, per kind, `{value, source}` entries where `source` is `default` or `user-set`: deck `length_m`, `width_m`, `top_m_above_ground`, `rail`, `rail_height_m`; pergola `length_m`, `width_m`, `height_m`, `post_spacing_m`; fire pit `diameter_m`; planting `length_m`, `width_m`, `species_class`, `mature_height_m`; fence `height_m`. Every default is a named constant in `slopepack/objects.py` (a first guess, never a rule). `provenance` is `{source: studio, method, acquired, status: designed, sigma_v_m}` with `sigma_v_m` the vertical sigma of the ground under the object, or null when no ground is known there. The loader keeps the existing rules (EPSG:2955, 2D, valid, non-empty), checks every param and refuses a Polygon for a fence or a LineString for anything else. A file with no `objects` layer is a version 1 file and loads with `objects: []`; a design of only objects has no `terraces` layer, so the loader no longer needs one when objects exist (it still refuses a file with neither). In `Options`, `objects` is a list of `DesignObject`.
- **Draft version 2 (built, P2; ADR 0023).** The Studio draft gains `objects` and `version: 2`. A version 1 draft, and the undo and redo history stored with it, opens as version 2 with `objects: []` and nothing else changed (`migrate_draft_dict`, applied when the state is read). `DraftV1` stays so a version 2 document is refused loudly by version 1 rules (`version` is `Literal[1]` and `objects` is an extra field), and version 2 code refuses a page that still sends version 1.
- **Object values and checks in `checks.json` (built, P2).** `options[].objects[]` (empty by default, so older readers of a document without it still validate) holds, per object: `footprint_area_m2` (or `length_m` for a fence), `ground_height_m`, `ground_drop_m` (highest minus lowest ground under it), for a deck `floor_level_m` (ground at the edge midpoint nearest the house, plus `top_m_above_ground`; with no house outline, the centre), `clearance_min_m` (floor minus the highest ground under the footprint, the ADR 0014 full-footprint clearance) and `clearance_far_end_m` (floor minus the ground at the opposite edge midpoint), for a planting `soil_to_add_m3`, and `checks[]`. Every value is a `Quantity` with provenance `object.<id>` (status `designed`, `sigma_v_m` = the sigma of the worst ground class under it) and the `dem.*` records; ground differences use `hypot` of the two sigmas, an upper bound when the errors are correlated; ranges are value minus and plus 2 sigma. A drop or clearance over the footprint needs ground under every sample point: with any point missing it is `unknown` with that reason, and `deck_above_ground` is `unknown`. A planting's soil is footprint area times `PLANTING_BED_DEPTH_M` (0.30 m, a default to confirm with a contractor), range for a depth of plus or minus `PLANTING_BED_DEPTH_TOLERANCE_M` (0.05 m, assumed). A deck, pergola, fire pit and fence add no soil in this model.
  - **M4 additions (all optional fields).** A fence with `follow` (`step` | `rake`) adds `panel_tops_m` (step: one level top per panel, from the ground at its uphill post plus `height_m`) and `max_height_above_ground_m` (sampled every half cell along each panel; a fence without `follow` is unchanged and gets no height check). A fire pit, shed pad or play area adds `pad_level_m`, `pad_cut_m3` and `pad_fill_m3` for a balanced implicit pad (level = coverage-weighted mean ground, a default). A planter adds `soil_to_add_m3` up to its top. A bench is decorative and gets no checks or quantities. The new rules `fence.max_height_m`, `shed_pad.max_area_m2` and `shed_pad.min_setback_m` are placeholders, so their checks are `unknown` with an `indicative` result.
  - Checks, each `pass`, `fail` or `unknown` with a reason: `inside_lot` and `clear_of_house` (a signed margin to the parcel line or the roof outline, decided only outside 2 sigma of `sigma_h_m`, as for every distance; within it the result is `unknown`; the roof outline includes eaves), `ground_under_object` (pass only on measured ground under every sample; missing or inferred ground is `unknown`), `deck_above_ground` (the ADR 0014 clearance: pass or fail only when the clearance is clear of 2 sigma, else `unknown`), `deck_min_setback`, `deck_rail_height`, `pergola_max_height`, `fire_pit_clear_of_house`, `fire_pit_clear_of_fence`. The last five rest on rules. While a rule is `placeholder` the check is always `unknown`, `rule_status` is `placeholder` and `indicative` shows what it would be if the placeholder were right; `ObjectRuleCheck` refuses to be built as pass or fail on a placeholder rule, and `tests/test_object_checks.py` asserts it for all five. With a `confirmed` or `default` rule, a check on a distance uses the parcel's or footprints' `sigma_h_m` and is decided only outside 2 sigma. A rule absent from the rules file gives `unknown` with that reason. A fire pit with no fence in its option is `unknown`: the lot's existing fences are not in the data.
  - `step_version` of `check` is 6. An option that has objects gets drainage `unknown` (a fail stands) with the reason that objects are not in the drainage model. `ChecksDoc` refuses an object check whose `rule` is not in `rules`, whose `rule_status` differs from the rule's, or that is not `unknown` on a placeholder rule.
  - **Bounds:** a fence is at most 100 m (`FENCE_MAX_LENGTH_M`), every numeric param at most 100 (`OBJECT_MAX_VALUE_M`), a footprint's extent must match its own `length_m`, `width_m` or `diameter_m` within 2 %, and a place that does not touch the terrain's extent is refused (`outside_terrain`) before the ground is sampled.
  - **Delivery:** an option of only objects is refused with `objects_only`; a mixed option is delivered without its objects and the manifest `notes` and the client page say so. `eave.json` and `trees.json` are staged with the pack (the delivered pack builds no `structures` section today, so they have no effect yet).
- **Studio endpoints for objects (built, P2).** `POST /api/v1/projects/<id>/objects` (`{expected_revision, kind, option, x, y, heading_deg?, end_x?, end_y?}`, EPSG:2955 metres; `end_*` only for a fence, which is dragged), `PUT .../objects/<object id>` (`{expected_revision, x, y}` to move the centre, and/or `{heading_deg}` to turn) and `DELETE .../objects/<object id>` (`{expected_revision}`). Each starts a job of kind `objects`. Studio sends a point; the engine builds the footprint from the named defaults, takes the ground sigma from the surface, rewrites `options.gpkg`, runs the check step and prepares the preview, all in one transaction with the draft change at revision + 1; a failure rolls everything back. Deleting the last object of a design with no terrace removes `options.gpkg` and the check outputs together. An object may be placed outside the lot: the engine says so with a failing check, not with a refusal.
  - **Viewer (built, P2):** `viewer/src/studio/objects3d.ts` draws the five kinds in code (instanced posts, rafters, rail posts and plants; no GLTF, no new dependency), opaque and labelled "designed by you" so they cannot be read as the hatched, translucent inferred items. `object-panel.ts` is the library and the per-object card (engine values with sigma or range; each check as pass, fail or unknown with its reason; a placeholder rule labelled "placeholder" with the indicative result). It computes no number. Place a kind, click the 3D yard (a fence: press, drag, release), drag an object to move it, drag the round handle or use Turn left and Turn right (15 degrees) to turn it, Delete to remove it.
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
  - **Viewer (P1b):** `viewer/src/yard/scene/massing.ts` draws the house (walls to the lower-roof or confirmed eave height, a schematic roof block up to the upper-roof height, no claim of roof shape), instanced tree crowns and fence ribbons, in code only. Estimates are translucent and hatched with a text label (value, sigma, acquisition date); a confirmed eave is solid. With `unknown` structures only the footprint outline and the reason are drawn. Toggles: House, Trees, Fences (3D only). Fences are `[]` today and the code path is covered by a synthetic test. Walls and roof are separate meshes: a confirmed eave makes only the walls solid; the roof stays hatched. The house label and legend say "roof shape schematic". Tree labels give the height with sigma and say the crown size is not measured. `fences[]` entries carry `sigma_v_m` and `dated`, both required for a `user-confirmed` fence. Not built: edge sigma measurement, a source for fences. The Fences toggle is disabled with "No fences found. Draw one to add it." while `fences` is `[]`, and links to the Fence tool in Design.
  - **Tree decisions (built, P1b follow-up).** Each tree candidate has `fingerprint` (a hash of its EPSG:2955 position rounded to 0.1 m, assumed stable for the same height pair), `outside_parcel_m` (how far its centre lies outside the parcel boundary, to 0.1 m; null when on or inside it; the search area is the parcel plus 2 m, so a neighbour's tree can be a candidate), `status` (`inferred`, `user-confirmed` or `removed`) and `decided` (date). The decision file is `trees.json` in the lot folder, an input of the package step (`package` `STEP_VERSION` 13). Confirming means only that the tree exists: its height stays the surface-model estimate with the same sigma, under the provenance record `structures.tree_confirmed` (status `user-confirmed`). A removed candidate stays in the pack with status `removed` and is not drawn. A decision that matches no candidate is named in `structures.note`, never dropped or moved. Studio endpoint: `PUT .../trees` with `{expected_revision, fingerprint, decision}` (`decision` `user-confirmed`, `removed`, or null to take it back) or `{expected_revision, clear_all: true}` (clearing every decision is never implied by a missing fingerprint). `structures.unapplied_trees` lists stored decisions that match no candidate, and the panel offers to clear each, job kind `trees`, code `no_tree` for an unknown candidate, rolled back whole on failure.
  - **Tree display (built).** A candidate whose centre is more than 2 sigma (`parcel_sigma_h_m`, the parcel line's own uncertainty) off the parcel and that you have not confirmed is called a probable neighbour's tree: not drawn by default and listed in the panel with its distance. One within 2 sigma is "near the line" and is drawn as usual. `outside_parcel_m` is null when the distance rounds to 0.0 m; the layer "Trees with centre off the parcel (3D)" shows it faint and unlabelled. Two tree labels closer than 4 m in plan keep only the taller, and the notes say how many were hidden.
- **`ground-qa` (built).** `slopepack ground-qa --surfaces <bundle>` writes `work/ground_qa.json`: the median of (federal DTM minus accepted City ground) on bare ground only, the robust spread (1.4826 x MAD), the cell count and a provenance record (status `measured`, `sigma_v_m` null with the reason). It is not `qa --against` because `qa` compares the accepted surface with a reference the user supplies, while `ground-qa` takes the federal bundle from the pipeline, restricts the comparison to bare cells and records a measured accuracy of its own. It is a measurement only: it changes no pack number and does not replace `PROJECT_VERTICAL_ACCURACY_M`. `unknown` with a reason and no numbers when there is no bundle, the ground is not a City 20 cm DEM recorded as converted from CGVD28, or fewer than 30 bare cells remain. See [ADR 0028](adr/0028-ground-accuracy-qa.md).
- **New rule entries (built, P2).** `deck.min_setback_m`, `deck.rail_height_m`, `pergola.max_height_m`, `fire_pit.min_clearance_to_house_m` and `fire_pit.min_clearance_to_fence_m` are in `rules/calgary.yaml`, all `placeholder` (the values 1.5, 0.9, 3.0, 3.0 and 3.0 are working numbers for the indicative result, not City values). The groups are optional in the loader, so a rules file from before P2 still loads. A check that depends on one returns `unknown`.
- **Deck clearance (built, P2).** ADR 0014's clearance logic is `deck_above_ground` (a geometric check with no rule) and `clearance_min_m`, `clearance_far_end_m`; the part that needs a rail-height rule is `deck_rail_height`, `unknown` while the rule is a placeholder.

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

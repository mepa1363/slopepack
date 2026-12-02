# Review: opengeos organisation and zz85/slop-cities

Date: 2026-12-01. Read-only research. Nothing was run or installed; only READMEs, licence files and repo metadata were read through `gh`. Everything fetched is treated as untrusted. No dependency is added by this note; every recommendation is a proposal and needs the owner's yes (CLAUDE.md).

## Verdict in one paragraph

Neither source gives slopepack something it lacks and must have. The engine already does slope, aspect, contours with sigma-aware intervals, spot heights, flow (WhiteboxTools, pinned) and a slope-coloured terrain mesh. The opengeos org is mostly Python and JS wrappers (leafmap, geemap-style tools), MapLibre plugins and AI helpers around the same GDAL and Whitebox stack. Its useful parts are **cross-checks and idea sources**, not dependencies. `zz85/slop-cities` is a link list (no code, no licence) of three.js city sims. It shows how others drape real terrain in three.js, nothing slopepack needs to import.

## What slopepack already does (so it is not recommended again)

- Slope, aspect, contours, spot heights from `work/dem.tif`, with per-cell sigma, contour interval at least 2 x sigma, aspect masked below `ASPECT_K x sigma_slope` (`steps/derive.py`).
- Flow direction and accumulation through WhiteboxTools (`wbt.py`, `whitebox>=2.3.6`), contours through GDAL.
- HRDEM and City of Calgary access (`sources/`), CGVD2013 datum rules, EPSG:2955 (ADR 0002, 0006).
- Viewer: three.js heightfield with slope colouring (0 to 40 %, `scene.ts`), contours, flow, spots. Three.js chunk is 532.56 kB against a 540 kB ceiling, so any viewer library is effectively excluded.
- House and tree candidates from DSM minus DTM (ADR 0022), sketch-to-shape design in ADR 0024.

## opengeos: projects that could matter

Org has about 300 non-fork repos, almost all by one maintainer (Qiusheng Wu), many created in 2026 with AI-assisted code. Star counts are high for the flagship tools; the new Rust and WASM repos are young (months old) and have a very high release cadence. Treat them as fast-moving, not stable.

| Project | What it does | Licence | Maturity | Use for slopepack |
| --- | --- | --- | --- | --- |
| **whitebox-wasm** (28 stars, Jun 2026) | Pure-Rust WhiteboxTools (733 tools) plus COG/LAS/LAZ I/O compiled to WASM; fork of `whitebox_next_gen` | Apache-2.0 | Young, active (push 2026-11-24, v0.7.4) | **Ignore for now.** We already run Whitebox in Python. Only interesting if slope or flow ever moves into the browser (live "what if I regrade here" preview). Different algorithm port than our pinned Whitebox, so results can differ; breaks the provenance tie to `WBT_VERSION`. |
| **richdem-rs** (3 stars, Nov 2026) | Pure-Rust port of RichDEM (depression filling, breaching, flow, terrain attributes) | **GPL-3.0** | Days old, README says generated with an AI model | **Ignore.** GPL is incompatible with shipping inside the product; unproven port. Original RichDEM (Barnes) is the real reference for depression filling if conditioning ever needs a second opinion. |
| **terrio** (344 stars, Oct 2026) | Pure-Rust raster, vector and point-cloud I/O with Python, JS, Rust and MCP front ends | MIT (GitHub shows "Other" because of header text; LICENSE file is MIT) | Active, 45 open issues | **Ignore.** rasterio/GDAL/pyproj already cover it, with CRS and datum handling we rely on. Replacing them would put the datum rules at risk for no gain. |
| **lidar** (315 stars, 2018) | Delineates nested surface depressions (puddle hierarchy) from DEMs | MIT | Mature but last release v0.8.4 in Jan 2025 | **Borrow the idea.** Depression and ponding areas are a real yard concern (water pooling against a wall or deck). The algorithm (level-set nesting) could be reimplemented with numpy/scipy in a check, with sigma applied. Low priority; do not add the package (pulls in extra dependencies). |
| **whitebox-python** (431 stars) | Frontend for WhiteboxTools | MIT | Last release Feb 2025 | **Ignore.** Equivalent to the `whitebox` package already in use. |
| **maplibre-gl-lidar** and **lidar-viewer**, `maplibre-gl-usgs-lidar`, `-noaa-lidar` | LAS/LAZ/COPC point-cloud viewers on MapLibre and deck.gl, with classification legends, percentile colouring, elevation filter | MIT | Small, active, young | **Ignore as dependency** (MapLibre and deck.gl would blow the bundle budget). **Borrow ideas:** classification legend with per-class toggle, percentile-clipped colouring, point picking. Useful when slopepack shows the phone scan or HRDEM classification. Alberta LiDAR is not served by the USGS/NOAA ones. |
| **maplibre-gl-splat** (39 stars) | Georeferenced Gaussian splat layer, three.js plus spark.js | MIT | Young | **Ignore.** Photo and scan reconstruction is an illustrative-only spike (ADR 0027), and splats have no metric guarantee. Revisit only for a visual layer. |
| **maplibre-gl-geo-editor** (35 stars) | Draw, freehand, union, split, scale, simplify, buffer for MapLibre (extends Geoman) | MIT | Young | **Borrow ideas** for P3: the list of edit operations (simplify, split, buffer, snap) is a useful checklist for the drawing correction report. Code is MapLibre-bound, so not reusable. |
| **cog-tiler-wasm** (13 stars) | Client-side XYZ tiles from COGs | MIT | Very young | **Ignore.** Only helps a map view, which Studio does not have. |
| **GeoLibre** (9.2k stars), **geolibre-rust**, **RustGIS** | Full GIS app (Tauri, MapLibre, 1,000+ browser tools), Rust GIS | MIT, MIT, Apache-2.0 | Very active, large | **Ignore.** A product to compare against, not a part. Its terrain, hydrology and LiDAR tools run in the browser, but with no provenance or sigma. Worth a look as a plain-language reference for how tools are named and described. |
| **leafmap**, **geoai**, **segment-geospatial**, **GeoAgent**, **geoai-skills** | Python mapping, SAM and deep-learning segmentation, agents | MIT | Mature (leafmap, geoai), active | **Ignore for the engine** (heavy ML dependencies, no numbers with uncertainty). `geoai`/SAM could one day propose tree and roof outlines to *confirm*, but that is ADR 0022 scope with a provider and weight-licence decision. Not now. |
| `geospatial-data-catalogs`, `aws-open-data-*`, `NASA-CMR-STAC`, STAC lists | Lists of open datasets | n/a (lists) | Active | **Ignore.** The Alberta HRDEM and Calgary sources are already wired; nothing here is better for a Calgary lot. |
| `whiteboxgui`, QGIS plugin repos, Solara/Streamlit templates, MyST templates | UI and tooling | MIT | Mixed | **Ignore.** |

Licence note: the org's own repos are almost all MIT or Apache-2.0, except `richdem-rs` (GPL-3.0). Licence texts were read for terrio only; others come from the GitHub API field.

## zz85/slop-cities

- What it is: an "awesome list" and map of browser city simulations inspired by `mrdoob/slop-newyork` (MIT, about 560 stars). Repo has `cities.yml`, a build script and screenshots. About 190 KB of JavaScript, created 2026-10-26, last push 2026-11-21, about 50 stars.
- Licence: **none declared**. All rights reserved by default. Nothing in it may be copied; it only links to other projects, each with its own licence (many have none).
- Relevance: the sims cover roads, buildings, trees and vehicles, and a few drape real elevation: Niseko (snowboard on real terrain), Zürich (swisstopo terrain), Auckland (LiDAR relief), Glens Falls (USGS terrain), Oslo, Tokyo Shibuya (PLATEAU), Neukölln (Berlin elevation model). The upstream `slop-newyork` has a `?ground=terrain` fork variant.
- What to take: only presentation ideas for the viewer, and only after reading each project's own licence. Nothing is metric. Heights are mostly visual (exaggerated or smoothed), which is the opposite of slopepack's rule. **Do not adopt anything.**

## Ideas for presenting slope in the viewer (borrowed, none needs a dependency)

1. **Show uncertainty in the slope colour.** Fade or hatch cells where `slope < k x sigma_slope` (we already mask aspect this way in `derive.py`). Today `slopeColor` in `scene.ts` ignores sigma. Fits "no false precision".
2. **Gradient-direction arrows or hachures** on a coarse grid, only where aspect is defined. Reads better than colour on a phone.
3. **Slope bands tied to rule thresholds** (for example 4:1 grade, 2 % drainage), not a continuous 0 to 40 % ramp, so colour answers a question.
4. **Per-class legend toggles** (from the LiDAR viewers) for ground, inferred and under-building cells.
5. **Vertical-exaggeration control** with the factor always printed (many slop cities exaggerate silently; slopepack must not).

## Ranked shortlist

| Rank | Item | Action | Licence | Dependency impact | Risk (accuracy, datum, performance) |
| --- | --- | --- | --- | --- | --- |
| 1 | Sigma-aware slope colouring and aspect arrows (own idea, from the LiDAR viewers' percentile and class legends) | **Borrow idea, build in-house** | n/a | None | Accuracy: improves honesty. Performance: tiny, colours are computed in the existing mesh pass. |
| 2 | `lidar` depression-delineation concept (ponding areas against walls and decks) | **Borrow idea, reimplement in numpy/scipy** as a check with sigma and a low/high area | MIT (idea only) | None | Accuracy: filled depressions are `inferred`; keep status `unknown` where sigma exceeds the depth. Cheap on a 20 cm lot raster. |
| 3 | Rule-threshold slope bands (4:1, drainage grade) in the viewer | **Borrow idea** | n/a | None | Rules are PLACEHOLDER until confirmed, so bands must show `unknown`, not pass. |
| 4 | LiDAR-viewer features: classification legend toggles and point picking for scan and HRDEM classes | **Borrow idea** for Studio scan view (P6) | MIT (idea only) | None | Do not import MapLibre or deck.gl: the three.js chunk has 7 kB of headroom. |
| 5 | `maplibre-gl-geo-editor` operation list (simplify, split, buffer, snap) | **Borrow idea** for the P3 correction report | MIT (idea only) | None | None, no code reused. |
| 6 | `whitebox-wasm` | **Ignore now; revisit** if live regrade preview moves to the browser | Apache-2.0 | New WASM artifact (size unknown; measure) | Different port from our pinned Whitebox, so provenance would need a second `WBT` version; performance and bundle risk. |
| 7 | `richdem-rs`, `terrio`, `GeoLibre`, `geoai` and the rest | **Ignore** | GPL-3.0 (richdem-rs) / MIT / MIT / MIT | Would replace or duplicate GDAL, rasterio, pyproj | Datum handling and provenance would be lost; `richdem-rs` GPL conflicts with distribution. |
| 8 | `zz85/slop-cities` | **Ignore (no licence, no metric content)** | none | None | Visual exaggeration conflicts with accuracy rules. |

## Caveats

- Not verified: runtime behaviour of any of these tools, benchmark speed, or WASM sizes. Only metadata and READMEs were read.
- Star counts and push dates are as of 2026-12-01.
- No tracked file was changed; this report is untracked and uncommitted.

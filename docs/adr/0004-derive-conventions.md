# 0004: derive conventions

Status: accepted (2026-11-26).

## Decisions

- **Outputs.** Vector layers (`contours`, `spots`) go to `work/terrain.gpkg` (EPSG:2955). Float rasters (slope, aspect, later flow) are GeoTIFFs in `work/`; float rasters in a GeoPackage need the gridded-coverage extension and are fragile. SPEC section 4 is updated. Each output has a provenance record per cell class.
- **Contour interval.** For each cell class (measured, inferred) the interval is the smallest of {0.1, 0.25, 0.5, 1.0} m that is >= 2 x that class's `sigma_v_m`. With the placeholder sigmas (0.158 m measured, 0.5 m inferred) that is 0.5 m and 1.0 m. A class whose sigma is above 0.5 m gets no contours (the rule has no answer); this is reported as a note. `--interval X` is accepted only if X >= 2 x sigma for every class.
- **Class clipping.** `gdal_contour` runs on the whole DEM at exact levels (`-fl`). Each line is clipped to the polygon of cells of its derived class (a cell is inferred if its 3x3 window touches an inferred cell), so the 0.5 m lines stop at the edge of the house area and the 1.0 m lines cover it. Index contours are every 5th interval.
- **Slope** is the Horn 3x3 gradient, in percent. A cell is valid only if its whole 3x3 window is valid. A cell whose window touches an inferred cell is inferred.
- **Slope noise.** Independent cell errors give `sigma_slope% = 100 * sqrt(12) / 8 * sigma / cell`, so 6.8 % for sigma 0.158 m on 1 m cells. HRDEM errors are spatially correlated, so this is a pessimistic bound. A single-cell slope of 5 % on flat ground is noise. M2's 5 % drainage check must fit over a longer baseline, not use one cell.
- **Aspect** is the downslope azimuth in degrees clockwise from north. On flat ground the slope noise is Rayleigh-distributed, so P(noise slope > k sigma) = exp(-k^2/2). Aspect is nodata below k = 2.45 sigma_slope (17 % slope at sigma 0.158 m on 1 m cells), a 5 % false-direction rate. Its provenance records the threshold's slope sigma (`quantity: slope_pct`); aspect has no scalar degree sigma.
- **Spot elevations** are bilinear heights at parcel corners (simplified at 0.25 m), roofline corners, and the highest and lowest measured cell centre inside the parcel (ties go to the first cell in row-major order). Corner sigmas add the 2 m horizontal uncertainty times the local gradient, in quadrature; a corner with no gradient is dropped. The high and low spots are DEM cells whose position is exact, so they carry the cell sigma only. `sigma_from` of contours and spots is inherited from the DEM record.
- **Tools.** Contours and GeoPackage output use the `gdal_contour` and `ogr2ogr` command-line tools (CI installs `gdal-bin`). The tool versions are part of the step fingerprint.

## Tests that catch a wrong assumption

Exact planes in `tests/test_terrain.py` (slope 5.000 %, aspect 216.87, 270, 90, 180, 0) and `tests/test_derive_step.py` (contour x positions within 1 mm, parcel corner heights within 0.1 mm).

## Flow (WhiteboxTools, issue 22)

Probed with WhiteboxTools v2.4.0 on synthetic grids (`tests/test_flow.py`):

- `d_inf_pointer` gives the azimuth of flow in degrees clockwise from north (east-dipping plane = 90, south = 180). `-1` means no downslope neighbour (flat ground, grid edge cells, pits). We keep `-1` as a real value in `flow_dir_deg.tif`; nodata (-32767) means no data.
- `d_inf_flow_accumulation(out_type="ca")` is contributing area in m^2 with the cell's own area included (a 1 m cell on its own is 1.0). On an east-dipping plane it counts 1, 2, 3, ... along a row. Cells on the grid edge still collect everything upstream of them inside the grid.
- The tool keeps the CRS, transform and nodata of its input. We still check that the grid is unchanged and refuse to use the output otherwise.
- **Inferred cells are nodata in the input**, so the house is an obstacle. Flow that reaches it is lost (it does not re-emerge downstream), which is the safe reading for a contractor: roof runoff goes to downspouts, not across the footprint. Accumulation counts only terrain inside the clipped area, so cells near the clip edge under-count what really drains to them from outside.
- Noise-level pits are smoothed and deeper depressions are kept as ponding (see 'Pit conditioning').
- The binary is pinned by version (v2.4.0) and by sha256 per platform. The `whitebox` package downloads it on first use. The pinned hashes were taken from the first download on each platform (trust on first use); they protect against a later change of the binary, not against one that was already bad. The hash is checked before the binary is run for the first time (not even `--version` runs unverified). The bytes that were hashed are copied to a private 0700 temporary directory and that copy is the one that runs, so a file swapped after the check cannot be the one executed (the copy is removed at exit; a killed run can leave 16 MB in the temp directory, and a `noexec` temp directory would stop it from running). To add a platform, compute `sha256sum` of `whitebox_tools` in the package directory and add it to `PINNED_SHA256`.

### Review notes on flow

- `whitebox` downloads the **latest** WhiteboxTools release, not a fixed one, so a new upstream release will fail the hash check until we repin. That is deliberate: it fails loudly. `get_wbt()` never downloads; the one download is `python -m slopepack.wbt fetch` (CI runs it before the tests), so the unit tests do not use the network.
- The binary's hash is checked before anything runs it, including `set_verbose_mode`, which runs the binary (we set the `verbose` attribute instead).
- Flow direction is published only where aspect is known (slope above 2.45 x its noise), plus `-1` for no downslope neighbour. Contributing area is published everywhere but is indicative on gentle ground, because the per-cell directions behind it are noise there.
- Pits: see 'Pit conditioning' below (issue 25).

### Pit conditioning (issue 25)

With sigma 0.158 m (HRDEM) or 0.026 m (City 20 cm), many one-to-three-cell pits are noise and fragment D-infinity accumulation. Before the flow step, pits no deeper than **2 x the random sigma of measured cells** are filled (a priority-flood depression filler of our own, `priority_flood_fill`, finds the pits and their depth; WhiteboxTools' FillDepressions panicked intermittently and deterministically on CI, so it is not used; only 8-connected regions whose deepest cell is within **that limit divided by the square root of the number of cells** are changed: independent noise averages down over a region, so a 4 m hollow 25 cm deep stays ponding even with the coarse HRDEM sigma); deeper depressions stay as ponding. Filling to the spill level leaves a flat cell, which D-infinity cannot route through, so the changed cells are then smoothed by harmonic interpolation (each takes the mean of its neighbours), solved exactly as a sparse linear system, which has no interior minimum and keeps a gradient (the new-pit count is reported in the derive notes). Tool inputs are written relative to the lowest valid cell: float32 has a 1.2e-4 m step at 1050 m, which would round away the small gradients routing needs. Cells that were smoothed are marked inferred in `flow_mask.tif` and in the flow provenance. WhiteboxTools' breaching tools were tried and also left a flat cell. WhiteboxTools calls that remain (D-infinity) are retried when no output appears, and run in verbose mode so the tool's messages reach our callbacks. Heights written to `terrain.gpkg`, slope and the pack are never changed; only the array given to the flow tool is conditioned. Caveat: the City's 0.026 m is for flat hard surfaces, so on grass the true noise (and the right limit) is larger.

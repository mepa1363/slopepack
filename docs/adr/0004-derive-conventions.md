# 0004: derive conventions

Status: accepted (2026-11-26).

## Decisions

- **Outputs.** Vector layers (`contours`, `spots`) go to `work/terrain.gpkg` (EPSG:2955). Float rasters (slope, aspect, later flow) are GeoTIFFs in `work/`; float rasters in a GeoPackage need the gridded-coverage extension and are fragile. SPEC section 4 is updated. Each output has a provenance record per cell class.
- **Contour interval.** For each cell class (measured, inferred) the interval is the smallest of {0.1, 0.25, 0.5, 1.0} m that is >= 2 x that class's `sigma_v_m`. With the placeholder sigmas (0.158 m measured, 0.5 m inferred) that is 0.5 m and 1.0 m. A class whose sigma is above 0.5 m gets no contours (the rule has no answer); this is reported as a note. `--interval X` is accepted only if X >= 2 x sigma for every class.
- **Class clipping.** `gdal_contour` runs on the whole DEM at exact levels (`-fl`). Each line is clipped to the polygon of cells of its class, so the 0.5 m lines stop at the edge of the house area and the 1.0 m lines cover it. Index contours are every 5th interval.
- **Slope** is the Horn 3x3 gradient, in percent. A cell is valid only if its whole 3x3 window is valid. A cell whose window touches an inferred cell is inferred.
- **Slope noise.** Independent cell errors give `sigma_slope% = 100 * sqrt(12) / 8 * sigma / cell`, so 6.8 % for sigma 0.158 m on 1 m cells. HRDEM errors are spatially correlated, so this is a pessimistic bound. A single-cell slope below this is not distinguishable from zero. M2's 5 % drainage check must fit over a longer baseline, not use one cell.
- **Aspect** is the downslope azimuth in degrees clockwise from north. It is nodata where slope is below its own noise, because the direction is not known there.
- **Spot elevations** are bilinear heights at parcel corners (simplified at 0.25 m), roofline corners, and the highest and lowest measured cell centre inside the parcel (ties go to the first cell in row-major order). Their sigma adds the 2 m horizontal uncertainty times the local gradient, in quadrature.
- **Tools.** Contours and GeoPackage output use the `gdal_contour` and `ogr2ogr` command-line tools (CI installs `gdal-bin`). The tool versions are part of the step fingerprint.

## Tests that catch a wrong assumption

Exact planes in `tests/test_terrain.py` (slope 5.000 %, aspect 216.87, 270, 90, 180, 0) and `tests/test_derive_step.py` (contour x positions within 1 mm, parcel corner heights within 0.1 mm).

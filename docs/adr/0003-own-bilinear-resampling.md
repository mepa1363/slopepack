# 0003: Own bilinear resampling in `clip`

Status: accepted (2026-11-26).

## Context

`clip` moves the HRDEM window from EPSG:3979 to EPSG:2955 on a grid aligned to whole metres. Both CRSs are NAD83(CSRS), so this is a pure projection change with no datum shift.

## Measurement

Test: a ramp raster in EPSG:3979 (affine in source pixel space, so bilinear is exact). We compared `rasterio.warp.reproject(..., Resampling.bilinear)` with the analytic value at each output cell centre, using pyproj's coordinates.

- GDAL differed by up to about 0.08 source pixels in position (up to 4 cm in height on a 0.5 m/m ramp).
- Setting `tolerance=0.0` gave bit-identical output. We did not find the cause. The default approximate transformer threshold is 0.125 px, which fits the size of the error, but we have not proven that.

## Decision

`steps/clip.bilinear_resample` samples the source with exact float64 cell-centre transforms from pyproj (no ballpark fallback) and does plain bilinear interpolation. Any cell whose 2x2 support touches nodata or lies outside the raster is nodata.

## Test that catches a wrong assumption

`tests/test_clip.py::test_reprojects_from_3979_with_bilinear` compares every sampled cell to the analytic ramp within 1 mm. It would fail with a half-pixel convention error (25 cm) or with the GDAL offsets above (up to 4 cm).

## Consequences

- Revisit memory use when the City 20 cm tiles (about 8k x 8k) arrive; the current code holds the whole window.
- The resampling error added by this step is still not in `sigma_v_m` (see placeholders in `clip.py`); `qa` will measure the total.

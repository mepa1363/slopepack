# 0012: Metric, gravity-aligned scan fusion

Status: accepted.

`uv sync --extra scan` installs the Open3D backend for local scan input and correspondence
search. Linux CI installs the wheel's
[documented runtime libraries](https://www.open3d.org/docs/latest/docker.html).
`slopepack fuse --scan scan.ply --metadata scan.json` requires explicit metric units,
gravity alignment and the up axis. Unknown scale requires an upstream scale survey.
For ARKit Y-up input the right-handed basis change is `(X, -Z, Y)`. Neither that change
nor ICP can adjust scale or tilt.

Scan metadata records `units: "m"`, `gravity_aligned: true`, `up_axis: "Y"` or `"Z"`,
`source`, `acquired`, `sigma_v_m`, `sigma_h_m` and `ground_only`. A scan with non-ground features
must provide confirmed bare-ground returns in a separate `--ground-scan` file in the same frame.

Confirmed `hard_ground` metadata has `crs: "EPSG:2955"`, `source`, `acquired`, `status` (measured
or user-confirmed), and a `polygons` array of two-dimensional GeoJSON geometries. DEM cell
centres with measured neighbours inside these regions provide target elevations and normals.
Optional `wall_planes` describe independently confirmed physical planes using the same CRS
and provenance, `vertical_datum: "CGVD2013"`, `start` and `end` XY endpoints, `bottom_m`,
`top_m`, and `sigma_h_m`. City roof outlines and ordinary measured DEM cells alone are
insufficient controls.

`--gps` is an optional WGS 84 latitude,longitude seed. Otherwise the parcel centroid seeds
rough placement. Search one-degree yaw candidates and refine separated matches. A manual seed
may supply version 1, the scan SHA-256, working CRS and vertical datum, and a `parameters`
object with `x`, `y`, `z` and `heading_deg`. Translation restores absolute easting, northing
and CGVD2013 height after the right-handed yaw from positive x towards positive y.
The solver operates relative to a local origin in float64.

Open3D supplies nearest matches. The Huber-weighted point-to-plane Jacobian has columns
`[nx, ny, nz, n·(-p_y, p_x, 0)]` for translation and yaw. Reject poor overlap, rank
deficiency, ambiguous orientation, nonconvergence, and point-to-plane RMS above 0.10 m.
Rank uses yaw scaled by its horizontal lever arm and a singular-value ratio of 0.001.
This keeps near-flat terrain from appearing informative after column scaling.
Registration consistency cannot independently certify absolute accuracy. Explicit
`--checkpoints` require at least five held-out samples on scan-measured cells and a
95th-percentile absolute residual no greater than 0.10 m.

The 0.1 m EPSG:2955 raster uses the lowest classified ground return in each occupied cell.
The blend rises linearly to full scan weight over 1 m inward from the observation boundary.
Gaps retain the DEM. Cells outside the supported DEM or touching inferred roof ground
cannot become scan-measured. The detailed source mask distinguishes measured DEM,
inferred DEM, scan and feathered cells. Scan sigma combines reference and scan error
with the fit residual and control wall uncertainty. Registered horizontal uncertainty carries
scan and reference uncertainty and stays unknown when the required reference uncertainty is
unknown. Accuracy estimates remain assumed pending independent field QA. Existing two-class
checks and viewer use conservative envelopes.
Feathered cells remain inferred when computing drainage and flow.

`run --scan ... --metadata ...` explicitly uses the accepted fused surface for later steps.
Running without a scan uses the base clip. The base raster and mask are never overwritten.
The fit hashes its input files with their roles and the calibration evidence that affects
checkpoint independence. Surface stamps prevent packaging derivatives or checks from a
different DEM.

Tests recover x, y and z within 2 cm and heading within 0.2 degrees, refuse an unobservable
plane, catch a reversed ARKit basis, and verify exact cell minima and feather weights.
Real-lot validation awaits measured checkpoints and confirmed controls.

## M8-01 field-trial note (Yard Designer)

The solver is unchanged: four parameters (x, y, z, heading), no free scale, no tilt.
`tests/test_fitted_scan_layer.py` recovers a known offset at site scale (easting 705123.456 m,
northing 5659876.543 m, local origin removed as `fuse` does) within 1 mm and 0.01°, from a seed
off by 8 cm, 6 cm, 5 cm and 1.4° (`fit_rigid`) and from a blind 0° heading with the exact x, y, z as the rough position (`search_headings`).
Measured on the M8-01 branch (not asserted by a test), worst errors on the 31 × 31 synthetic surface: with no noise 3.1e-10 m and 2.8e-12°;
with seeded 0.5 mm Gaussian noise on every scan point 0.16 mm and 0.0007°. The test places scan
points on the control vertices. Scan points between the vertices of a coarse curved surface add a
tangent-plane bias that this test does not measure. These figures concern consistency only.
They say nothing about absolute accuracy:
registration consistency cannot certify it (above), and `independent_accuracy_status` stays
`unknown` until measured checkpoints exist.

`package --fused` writes the placed scan into `pack.json` as `fitted_scan`: points in the
pack-local frame (rounded to 1 mm), the four solved parameters, the registration RMS, and
`sigma_v_m` / `sigma_h_m` copied from the fused DEM's `scan_measured` provenance (reference terrain,
scan, fit residual and walls), so one pack never gives the same scan two sigmas. The viewers label
the layer with that sigma and "accuracy unverified" until checkpoints pass. It is a toggleable layer
and never feeds terrain, checks or the design.

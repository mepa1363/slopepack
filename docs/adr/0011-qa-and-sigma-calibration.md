# 0011: QA residuals and explicit sigma calibration

Status: accepted.

`slopepack qa --checkpoints points.csv` accepts IDs, EPSG:2955 `x` and `y` in metres
or WGS 84 `lat` and `lon` in degrees, `height_m`, and `vertical_datum` per row.
Projected coordinates use the lot's working CRS. Use distinct surveyed checkpoints.
The tested raster and its sidecar mask must share the same projected grid and declare
CGVD2013. Checkpoint samples use bilinear interpolation with a full valid 2 × 2
neighbourhood. A neighbourhood containing both measured and inferred cells is inferred.

`slopepack qa --against reference.tif` compares at tested DEM cell centres. The reference
must declare its vertical datum in a compound CRS, a `VERTICAL_DATUM` tag, or the
`--against-datum` argument. Any declarations must agree. Apply the raster band scale
and offset. Heights must be in metres. Convert CGVD28 with the pinned NRCan grids
before comparing heights. Refuse everything other than CGVD2013 and CGVD28.
`--surface` selects a tested raster with its own provenance and source mask.

Report tested height minus reference height by cell class. The empirical 95th percentile
uses the nearest rank of the absolute residuals. The comparison passes if RMS is no
greater than the tested class's stated sigma and at least five distinct usable observations
exist. A second DEM comparison measures agreement between the two surfaces. It requires
five distinct reference pixels per class even if the tested grid samples those pixels more
often. Copies of the tested DEM give an unknown verdict. A second DEM cannot update sigma.

## Relative tapes

The local yard template has `id,set,tape_m_from_start,height_m_above_first_point` columns.
Those measurements carry relative heights, and yard descriptions give no machine-readable
origin or bearing. QA refuses to infer either from the descriptions. Once surveyed anchors
are available, pass `--anchors anchors.json` with one object per set:

```json
{
  "front": {
    "x": 705002.5,
    "y": 5659002.5,
    "bearings_deg": {"T1": 90, "T2": 90},
    "max_shift_m": 2,
    "shift_step_m": 0.25
  }
}
```

Coordinates are EPSG:2955 and bearings are clockwise from grid north. Give every
non-reference station a measured bearing. QA shifts the origin and station along the
station's tape direction and compares their height difference. It scores the same set of
usable stations at every declared shift. The nominal result uses zero shift. The fitted
result stays unknown for a tied minimum, a minimum at the search boundary, or fewer
than five stations. The reference row is excluded from error statistics. Relative or
fitted residuals cannot validate absolute heights or set a sigma.

## Recorded override

`--record-sigma measured` or `--record-sigma inferred` is an explicit opt-in after comparing
the base clipped DEM against absolute checkpoints. The recorded class sigma is measured
RMS, including reference error and bias. Require five usable points and positive RMS.
Refuse a result below a source's separately stated random error. Store the old and new
sigma, observations, reference and report fingerprints, assessment date, source project,
acquisition and DEM/mask fingerprint in the lot's optional `project.json`.

The next clip verifies the immutable report in `work/qa_evidence/` against its SHA-256
and the recorded class metrics, then applies only the selected classes. Report hashes
and their source evidence remain local. The tested DEM's provenance sidecar records
the archived report for each calibrated class, so editing the pending override cannot
change which evidence QA compares against. Reusing calibration checkpoints gives an
unknown validation verdict for the affected class, including when the same locations
are moved to a new file.

Changing the raster, mask or source invalidates that calibration. QA without the recording
flag only updates `work/qa.json`. A later diagnostic report does not rewrite the evidence.
Removing the local override restores the source assumptions when clipping again.

Exact synthetic tests cover signed bias, RMS, maximum, percentile, the five-point gate,
datum refusal, the relative shift, and refusal to reuse a calibration on a changed grid.

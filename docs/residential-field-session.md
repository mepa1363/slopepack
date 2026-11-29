# Residential field session worksheet

Complete a copy in the private local project folder. Record the intended design task and every feature it depends on before starting the fit. The homeowner and the independent verifier supply separate evidence.

## Before capture

| Decision | Fill in privately |
| --- | --- |
| Owner consent for the specified local use | |
| Retention period, access and deletion decision | |
| Separate permission for de-identified disclosure | |
| Field lead and independent verifier | |
| Intended task, site extent and known site changes | |
| Inventory freeze date and revision | |
| Reference CRS, datum, units and instrument uncertainty | |
| Fixed photo viewpoints and common replay extent and camera | |

Freeze one row per task-required feature and attribute before fitting. Use separate identifiers for registration anchors and reserved checks. The verifier keeps withheld measurements outside the fit and correction workflow. Record inaccessible or occluded attributes and keep them in the denominator.

| Feature and attribute ID | Critical? | Units | Allowed error and rationale | Instrument, uncertainty and repeats | Role and control ID | Occlusion or missing reason |
| --- | --- | --- | --- | --- | --- | --- |
| | | | | | | |

## What to capture

| Capture | Instructions |
| --- | --- |
| Photographs | Take overlapping oblique views from both back corners toward the house and from the house toward the rear boundary. Photograph each side yard and uphill and downhill across the grade. Take overview and close-up views of thresholds, deck supports, stair runs, retaining faces, fences, tree trunks and drainage outlets. Log position, viewing direction, date and any obscured features. |
| Dimensions and levels | Measure door thresholds and opening extents, deck corners and underside heights, stair widths and risers, fence lines, tree trunk position and diameter, and drainage inlets and outlets. For retaining walls, measure both ends and corresponding crest and toe points, changes in direction and the grade on both sides. Record repeats, instruments, units and estimated error. |
| Metric scans and alignment | Capture the house-to-yard transition and split levels with a metric, gravity-aligned scan. Retain original files and device metadata. Mark well-spread, unambiguous fixed points visible in both the scan and field survey. Include anchors at more than one height where possible. Keep a separate control log with the coordinates, datum and measurement uncertainty. |
| Independent controls | Ask the verifier to measure separate upper and lower ground points, crest/toe pairs, and critical feature corners and dimensions. Reserve these checks before processing and release them only after freezing the reconstruction. Record independent repeats and missing or inaccessible points. |

Use the [QA checkpoint format](adr/0011-qa-and-sigma-calibration.md) for independent measurement replay. The existing 0.10 m p95 gate applies only to eligible scan-measured cells with at least five independent absolute checkpoints.

Keep consent, address, media, scans and control logs local with access limited to approved participants. Ask the owner to confirm permitted uses, retention and any de-identified disclosures separately. Keep the verifier’s checks in a separate restricted folder.

## Replay and decision

Use the same extent, camera and reserved controls. Record a reason for any unavailable variant. Record acquisition and correction minutes, cold and warm processing time, bytes, licence and incremental cost.

| Variant | Revision or unavailable reason | Time, bytes and cost |
| --- | --- | --- |
| Baseline | | |
| Municipal terrain | | |
| Paired surfaces | | |
| Above-ground extraction | | |
| Municipal buildings | | |
| Vegetation | | |
| Original LiDAR returns | | |
| Homeowner enrichment | | |
| Combined twin | | |

For each replay report signed XY and Z bias, RMSE, p95 and maximum error, dimensions, slope, breakline offset, critical-feature omissions and unknown or inferred coverage. Report the verified open-data and post-capture fractions against the same frozen inventory. Record homeowner recognition on unseen views and the verifier’s scoped accept, reject or inconclusive decision separately. An unresolved critical feature blocks release. Share only approved de-identified findings after verification.

# Field validation runbook

Use this for MVP Gate 2 (see [MVP.md](MVP.md)). It builds on the [residential field session worksheet](residential-field-session.md). Nothing from a real lot is committed. Lot folders, consent records, checkpoints and reports stay under the gitignored `lots/` folder.

## Choose and name the lots

Pick at least three: a simple slope, a steep or terraced lot, and an obstructed or uncertain site. Use anonymised IDs (`lot-A`, `lot-B`, `lot-C`). Keep the address-to-ID map only in your private notes.

## Before the visit

1. Get written owner consent for the specified use, retention period and any de-identified disclosure. Store it in `lots/<id>/private/consent/`.
2. Choose an independent verifier. The verifier keeps the withheld checkpoints outside the fit and the correction workflow.
3. Decide the measurement instrument and its uncertainty. Heights must be on **CGVD2013** or **CGVD28**. The QA step refuses an undeclared or any other datum, so convert ellipsoidal GNSS heights first and record how.

## Build the base model

```bash
uv run slopepack init "<address>" --name lot-A
uv run slopepack run --lot lots/lot-A
```

Record data vintage, coverage and the source DEM from `work/dem_sources.json` in your private notes.

## Check the base surface

Give the verifier a checkpoint CSV template. Each row needs a unique ID, one coordinate pair (x/y in EPSG:2955 or lat/lon), a height and a declared vertical datum. Details and the relative-tape variant are in [ADR 0011](adr/0011-qa-and-sigma-calibration.md).

```bash
uv run slopepack qa --lot lots/lot-A --checkpoints lots/lot-A/private/checkpoints.csv
```

Report signed bias, RMS and p95 per lot.

## Scan accuracy (at least one lot)

1. Capture a metric, gravity-aligned scan (see the worksheet).
2. Fit with `slopepack fuse`, or use the Capture workspace in Studio. The fit solves four parameters only: x, y, z and heading.
3. Validate with at least five scan-measured checkpoints that were held out of the fit. The gate is p95 absolute residual of 0.10 m or less.
4. If you cannot meet this, label scan accuracy **unverified** and make no field-certified claim.

## Record the result

Write the per-lot results into your private notes, then summarise them with anonymised IDs in the Gate 2 rows of `docs/verification/STUDIO_V0_REPORT.md`. Do not copy addresses, scans, checkpoint coordinates or consent text into the repository.

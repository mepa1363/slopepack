# 0006: City of Calgary 20 cm DEM: horizontal system and CGVD28 heights

Status: accepted (2026-11-27). Supersedes the open items in ADR 0001 about the City DEM.

## What the delivery says

The City's delivery notes (pasted by the owner, 2026-11-27) state: vertical datum **CGVD28**, geoid model **GSD95 (ITRF version)**, orthometric heights in metres, horizontal system **3TM NAD83 Alberta 114W (EPSG:3776)**. The `.prj` is `NAD_1983_3TM_114` (original NAD83, not NAD83(CSRS)); the `.asc` has no datum metadata. The file name says LiDAR 2022-2024.

## Decisions

- **Heights.** CGVD28 heights are converted to CGVD2013(CGG2013a) explicitly with NRCan's grids (`ca_nrc_CGG2013n83.tif` and `ca_nrc_HT2_2010v70.tif` from cdn.proj.org, open licence), through PROJ. `grids.fetch` is the only download; `grids.use` verifies pinned sha256 values and never downloads. A missing or changed grid, a "ballpark vertical" operation, or a zero shift is an error. At lot-001 the shift is **+0.159 m** (CGVD2013 = CGVD28 + 0.159 m) and varies by about 2 mm over 2 km.
- **Check against HRDEM.** Before conversion, City 20 cm minus HRDEM over lot-001 was -0.19 m (median). After adding 0.159 m it is about -0.03 m. That agreement supports both the stated datum and the conversion. It is not proof: vintage differences and horizontal misalignment also contribute.
- **Added uncertainty.** The City's heights come from the GSD95 geoid, while the official CGVD28 to CGVD2013 transformation (HT2) assumes CGVD28 as defined by the HT2_2010v70 model. The difference between those is not documented, so the conversion carries an assumed extra sigma (a placeholder, to be measured against level checkpoints).
- **Horizontal.** The DEM is in original NAD83. The City vectors (parcels, rooflines) are probably in the same realisation, so against each other they are consistent; against HRDEM (CSRS) there is an offset of about 1 to 2 m. The conversion to EPSG:2955 uses PROJ's NAD83 to NAD83(CSRS) null shift (stated accuracy 2 m); the Alberta grid `ca_nrc_ABCSRSV4.tif` would tighten that and is not fetched yet.
- **No default datum.** `dem --source city20` requires `--vertical-datum`; it is recorded as a user-stated input.

## Tests that catch a wrong assumption

`tests/test_grids.py`: the shift at the test lot is +0.159 m (snapshot of the grids), smooth across a lot and independent of height, a missing grid or changed hash raises, and fetch verifies and removes a bad download.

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

## Sigma bookkeeping (placeholders)

- City 20 cm measured cells: random part 0.026 m (the City's +-5 cm at 95 % on flat hard surfaces, divided by 1.96); total sigma_v = hypot(0.026, 0.10) = 0.103 m, the 0.10 m being a placeholder for the CGVD28 to CGVD2013 step. Cells under roofs: random part 0.20 m (local interpolation), total hypot(0.20, 0.10) = 0.224 m. All `sigma_from: assumed` until `qa` compares with level checkpoints. Horizontal sigma 2.0 m (the NAD83 to CSRS null shift).
- Contour intervals use the total sigma (0.25 m measured, 0.5 m inferred). Slope and aspect noise use the **random** part only, because a shared offset such as the datum shift (it varies about 2 mm over 2 km) does not change slope. Caveats: 0.026 m is the City's figure for flat hard surfaces and is optimistic on grass and slopes; and per-cell slope noise at 0.2 m cells is still about 5.6 % (1 sigma), so aspect and flow direction appear only above about 14 % slope. Slope over a longer baseline (about 1 m) is a follow-up.
- ADR 0004 says slope noise uses `sigma_v_m`; for a source that gives `sigma_random_m` it uses that instead.

## Other decisions from review

- `acquired` shows "2022" for a 2022-2024 survey (one date fits the schema); the method text says so.
- File names that do not match the City tile pattern are refused, because the name would be published as the data source.
- A datum declared inside the file that disagrees with `--vertical-datum` is refused (the data would be shifted twice).
- Pack size: a 0.2 m heightfield makes `terrain.bin` about 25 times larger; for a typical lot `index.html` is about 1.6 MB. `package` reports when the pack passes the 2 MB budget. A coarser heightfield for the viewer is the option if it matters.
- **Licence:** the City's purchase terms for redistributing derived data have not been checked. Confirm them before a pack built on this data goes to a contractor.

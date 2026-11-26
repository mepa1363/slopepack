# 0002: Working CRS and vertical datum

Status: accepted (2026-11-26). Data-source decisions live in 0001 (to come).

## Decisions

- **Horizontal:** all geometry is stored in EPSG:2955, NAD83(CSRS) / UTM zone 11N, double precision, metres. Only the viewer uses float32, relative to a local origin.
- **Vertical:** CGVD2013 only. HRDEM is CGVD2013. Anything else is converted explicitly with PROJ and the NRCan grids, or refused. v0 refuses; no conversion code exists yet. `geodesy.require_single_datum` raises `DatumMismatchError` on mixed, unknown or non-CGVD2013 inputs, and `clip` must call it.

## Assumptions and how they are tested

| Assumption | Test |
| --- | --- |
| EPSG:2955 is NAD83(CSRS) / UTM 11N | `test_working_crs_is_nad83_csrs_utm11` |
| Central meridian 117°W maps to E = 500000 exactly (so no hidden shift is applied from NAD83(CSRS) geographic) | `test_central_meridian_maps_to_false_easting` |
| Mixed or non-working vertical datums are refused | `tests/test_geodesy.py::test_mixed_datums_refused` and related |
| **WGS84 is not NAD83(CSRS).** In Calgary, transforming from EPSG:4326 moves a point by about 1 m. Phone GPS and any WGS84 source must not be treated as already in the working CRS. | `test_wgs84_input_differs_from_nad83_csrs_by_about_a_metre` |

## Consequences

- `to_working_crs` takes no default source CRS. Callers state it.
- City of Calgary data is probably NAD83 (original) or Alberta 3TM. Its exact CRS and realisation are confirmed in issue 4; if it is NAD83 (original) the offset to CSRS in Alberta is metre-scale and must be handled before parcels are overlaid on the DEM.
- Grid scale factor at Calgary is about 1.0001; negligible for lot-size work (spec section 7).

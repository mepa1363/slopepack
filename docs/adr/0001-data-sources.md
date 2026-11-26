# 0001: Data sources

Status: accepted (2026-11-26, proposals below approved by the owner). Refines SPEC section 5. Recorded fixtures: `tests/fixtures/sources/`.

## HRDEM (NRCan CanElevation)

| Item | Finding |
| --- | --- |
| Record | open.canada.ca package `957782bf-847c-4644-a757-e383c0057995` (same record as geo.ca) |
| STAC root | `https://datacube.services.geo.ca/stac/api/` |
| Collection | `hrdem-lidar`: one item per LiDAR acquisition project, 1 m or 2 m. Not `hrdem-mosaic-1m/2m`, which mosaic across projects (spec: no edge-matching, never mix projects silently). |
| Search | `GET /search?collections=hrdem-lidar&bbox=W,S,E,N` |
| Assets | `dtm`, `dsm` (cloud-optimized GeoTIFF on S3 `canelevation-dem`), `dtm-vrt`, `extent` (geojson), `coverage` (gpkg), `thumbnail` |
| Licence | Open Government Licence - Canada 2.0 (`OGL-Canada-2.0`) |
| Vertical datum | CGVD2013, stated in the collection and record text only. **The COG carries a 2D CRS (EPSG:3979) and no vertical CRS**, so the datum cannot be read from the file. |
| Native CRS | Record says source tiles are UTM NAD83(CSRS). **The STAC COGs are reprojected to EPSG:3979** (Canada Atlas Lambert, 1 m pixels) |
| Calgary | Item `NRCAN-Calgary_West_utm11_2020-1m`, datetime 2020-10-08; a single project at the downtown test point |
| Size | One item is a whole project: 66,553 x 101,067 px, with overviews. Windowed reads are required. |

### Contradictions with the spec

1. **Resampling.** Spec section 5/7 assumes DTM tiles in UTM. The STAC COGs are already resampled into EPSG:3979, so `clip` would resample twice (source UTM, then 3979, then 2955). Resampling method of NRCan's reprojection is not documented in the collection. Needs a decision: accept and add the extra error to `sigma_v_m`, or find the native-UTM downloads. The download tree (`.../highresolution_hauteresolution/dtm_mnt/NRCAN/`) returned HTTP 404 for the directory listing from this machine, so native tiles are unconfirmed.
2. **Datum check.** The datum guard (`geodesy.require_single_datum`) needs a datum per input. For HRDEM it must come from the collection metadata, written into the provenance by `dem`, not read from the raster. `clip` should still refuse a raster that does carry a vertical CRS other than CGVD2013 (`geodesy.vertical_datum_from_crs`).
3. **Acquisition year.** `proj` item `datetime` is the acquisition date for `dem --check` and provenance `acquired`; project name comes from the item id.

## City of Calgary open data (Socrata, `data.calgary.ca`)

| Need | Dataset | ID | Geometry served | Notes |
| --- | --- | --- | --- | --- |
| Address | Parcel Address | `9zvu-p8uz` | point (`location`, `point`) | Updated weekly. Metadata says "WGS84/Web Mercator" (inconsistent). |
| Parcel polygon | Current Year Property Assessments (Parcel) | `4bsw-nn7w` | multipolygon | **No dedicated cadastre dataset exists in the catalog.** Parcels come from the assessment roll; titled parking stalls and storage units are excluded. Join to address by `address`/spatial. |
| Footprint | Buildings (DAS Building Roof Outline) | `uc4c-6kbd` | multipolygon | **Rooflines, not foundations.** Source accuracy stated as 15 cm. |
| 3D buildings (reference only) | 3D Buildings - Citywide | `cchr-krqg` | polygon, ground and roof elevations | Native CRS stated as EPSG:3776. LiDAR Aug 2018, 2020 updates. |

- **Licence:** all four use "Open Calgary Terms of Use" (`data.calgary.ca/d/Open-Data-Terms/u45n-7awa`). It is a City licence, not OGL-Canada; attribution wording is to be confirmed before redistributing a pack.
- **Rooflines:** eaves overhang the foundation, so the footprint overstates ground contact and the masked (`inferred`) DEM area is larger than the building. This is conservative for the DEM mask. It is not valid as a foundation plane for the M4 scan fit or for the drainage zone (`foundation_drainage.zone_m`), which must measure from foundation; treat that check as `unknown` until a foundation offset is confirmed.
- **CRS ambiguity (unresolved, needs a decision).** Socrata serves GeoJSON as EPSG:4326, but the one dataset that states a native CRS (`cchr-krqg`) says EPSG:3776, which is NAD83 (original) / Alberta 3TM, not NAD83(CSRS). Original NAD83 to CSRS has a best-available PROJ operation of 2 m accuracy here. WGS84 to CSRS is about 1.25 m (ADR 0002). So City vectors have a 1 to 2 m horizontal uncertainty against HRDEM unless the realisation is confirmed. This is bigger than the DEM's cell size, and it shifts parcels and footprints relative to terrain. Proposed handling: treat the served 4326 as NAD83(CSRS) geographic only after checking the offset against a known building edge in the DEM on lot-001, record the measured offset, and carry it as horizontal uncertainty.

## City 20 cm DEM

Not discoverable via the catalog (manual purchase through City Online). CRS and vertical datum still to be confirmed from the delivered file before first use.

## Township Canada

Probed 2026-11-26 (key in `.env`, never committed). Spec use (pick the City tile to buy) is unchanged.

- Endpoint: `GET https://developer.townshipcanada.com/search/coordinates?location=<lon>,<lat>&survey_system=DLS&unit=Section`, key in the `X-API-Key` header. `unit=Section` works and returns `legal_location` such as `15-24-1-W5` (section-township-range-meridian).
- Response: a GeoJSON FeatureCollection with a `grid` feature (MultiPolygon, section boundary) and a `centroid` feature (equals the query point).
- A point outside the DLS survey (tested with Vancouver) answers 200 with `{}`. A 404 is undocumented, so it is an error, not "no section".
- The service also accepts `lat,lon` order and still answers, so we never trust the answer without checking it: the returned section must contain the parcel centroid we sent.
- Coordinates are treated as EPSG:4617, like the City vectors. The stated accuracy of Township's grid is unknown; `SIGMA_H_M = 2.0` is the City realisation ambiguity and is used as the edge margin here until the grid accuracy is measured.
- Decision: the section is looked up at the **parcel centroid** (SPEC section 5), and is `known` only if the parcel padded by 2 m lies inside that one section. A parcel near or across a section line is `unknown` with the candidate section, because the City DEM tile to buy would be ambiguous.
- Removing the key later reruns `resolve` and records `unknown`; a cached answer is not kept without a key.

## Open

- Native-UTM HRDEM availability and the 3979 resampling method.
- Realisation of the City vector coordinates (CSRS vs original NAD83).
- Foundation offset for the rooflines.

## Decisions (accepted)

1. Use the `hrdem-lidar` EPSG:3979 COGs; add the extra resampling error to `sigma_v_m` (`sigma_from: assumed` until `qa` measures it).
2. Take the vertical datum (CGVD2013) from the collection metadata, write it into provenance in `dem`; `clip` refuses any raster that carries a different vertical CRS.
3. Treat City 4326 vectors as NAD83(CSRS) geographic, measure the offset against a building edge in the lot-001 DEM, record it, and carry it as horizontal uncertainty.
4. Footprints are rooflines. The foundation-drainage check returns `unknown` until a foundation offset is known.

# 0005: Local origin and heightfield encoding

Status: accepted (2026-11-26).

## Decisions

- **Origin.** `pack.json` has `origin = {e, n, h}`: the parcel centroid rounded to whole metres in EPSG:2955, and the mean measured cell height rounded to a whole metre in CGVD2013. They are stored as float64 JSON numbers. All pack geometry is relative to it, so the viewer's float32 values stay small and exact to well under a millimetre.
- **Heightfield.** `terrain.bin` holds row-major little-endian arrays, row 0 = north, one per buffer listed in `pack.json` with byte offset and element count (offsets are multiples of 4): `z` (float32, height minus `origin.h`, NaN = no data), `status` (uint8: 0 outside, 1 measured, 2 inferred, the same as `dem_mask.tif`), and float32 `slope_pct`, `aspect_deg`, `flow_dir_deg`, `flow_acc_m2` (NaN = no data). `x0, y0` are the local coordinates of the north-west cell centre.
- **Vectors** (contours, spots, parcel, footprints) are in pack.json in local metres rounded to 0.01 m. Their heights stay absolute (CGVD2013) so nobody has to add `origin.h` to read a spot elevation. Each contour and spot has a `prov` key `<layer>.<class>` that resolves in `provenance`.
- **Provenance** for every layer is in `pack.json`, one record per cell class, so the viewer can show `h ± sigma` and its source.
- **Inlining.** A `file://` page cannot fetch a sidecar file, so when a viewer is built `index.html` carries `pack.json` and the base64 of `terrain.bin` in `<script id="pack">` and `<script id="terrain">`. `pack.json` and `terrain.bin` are also written next to it.

## Tests that catch a wrong assumption

`tests/test_package.py`: heights recovered within 1 mm, status equal to the mask, NaN exactly where the rasters have nodata, vertices recover project coordinates within 1 cm, buffers aligned and inside the file, every `prov` key resolves, the pack is under 2 MB.

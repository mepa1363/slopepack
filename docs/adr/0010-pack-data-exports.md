# 0010: Pack data coordinates and lossless delivery

Status: accepted.

GeoPackage vectors and CSV spot coordinates keep the source EPSG:2955 ordinates. The GeoJSON
export transforms horizontal coordinates to WGS 84 using the existing always-XY PROJ helper.
GeoJSON positions have two ordinates. Heights remain metre values in CGVD2013 and each
height-bearing feature records its vertical datum. No vertical transform or viewer coordinate
rounding applies to the engineering exports.

The built viewer opts into gzip for its embedded Pack JSON and heightfield, and for the
`terrain.bin.gz` sidecar. It inflates the same bytes in memory before reading the offsets
defined in ADR 0005. Legacy HTML templates and standalone package writes keep the raw
`terrain.bin` sidecar and uncompressed JSON slot. The packaged viewer stays a single HTML file.

`test_golden_pack` tests the WGS 84 location of a known projected corner, its unchanged
CGVD2013 height, projected GeoPackage metadata, and equality of embedded and sidecar
payloads after inflation. The viewer browser tests open the compressed pack from a file URL.

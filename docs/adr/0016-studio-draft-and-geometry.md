# 0016 Studio draft and geometry

Version 1 drafts store units in metres, horizontal CRS EPSG:2955 and absolute CGVD2013 grades. Geometry uses explicit `geometry_projected` fields. The coordinates remain double precision through the API and GeoPackage. The canvas converts between local and projected coordinates using the pack origin. The output GeoJSON retains the engine's WGS 84 interchange rules.

Studio keeps stable draft IDs and maps them to the engine loader's generated terrace, wall and keep IDs. Alternatives use the existing A/B/C engine slots with user-facing names. Keep areas apply across alternatives. Draft changes and bounded history persist locally. Studio stages the GeoPackage and invokes the existing validator before replacing the engine input. A saved legacy GeoPackage can be imported. Studio checks for external changes and unsaved WAL edits before replacing it.

Studio uses the portable viewer's terrain decoder, Three.js scene and probe, profile and design-height routines. The north-up plan uses projected paths for vertex editing and screen-pixel snapping. The portable viewer remains a separate read-only entry point. [Spatial editing research](../research/studio-spatial-editing-tools.md)

# 0008: DXF project coordinates

Status: accepted.

The pack stores local offsets in projected metres. DXF export restores easting and northing by
adding the pack origin, with no reprojection. Contour, terrace and spot heights in the pack are
already absolute CGVD2013 metres. The exporter writes those heights directly. Plan-only geometry
uses the DXF drawing plane.

The header declares metre units, EPSG:2955 and CGVD2013. A GIS import must assign EPSG:2955 to
the DXF layer. The custom header values document the CRS and datum for CAD readers.

`test_dxf_is_written_in_project_coordinates_with_the_spec_layers` checks the exact easting,
northing and elevation of a synthetic terrace. It catches a missing origin, a swapped axis or
an origin height added to an already absolute level.

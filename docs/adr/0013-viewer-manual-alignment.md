# 0013: Manual scan alignment in the viewer

Status: accepted.

Prepare a base pack with `slopepack package --alignment-scan scan.ply
--alignment-metadata scan.json` after deriving the base DEM. This works when automatic
fusion has no accepted result. A successful `run --scan ... --metadata ...` carries the
same preview. Use the Open3D input reader and metric/gravity checks from ADR 0012.
The pack stores a deterministic preview of up to 30,000 normalized Z-up scan vertices,
the original file hash and the scan provenance. It keeps scan coordinates local and
leaves the source file outside the pack.

In Alignment, pick a scan feature followed by its matching map point. Plan and side
projections preserve the original scan vertex ID. Map picks use the DEM's bilinear
height on measured ground, with snapping to measured pack spot heights. The map axes
are grid east and grid north in EPSG:2955 with heights in CGVD2013.

The fit requires three distinct pairs and sufficient horizontal spread. Center the
points in local coordinates and compute a yaw using the horizontal cross-covariance
and dot product. Translation aligns centroids in all three axes. The per-pair residual
is the Euclidean 3D distance after applying the pose. Apply and download are unavailable
above a 0.10 m RMS or when the pairs cannot determine a yaw. Editing any pair clears the
preview and previously exportable result. An accepted preview displays the transformed
points in the map and 3D scene. Its point agreement is separate from field QA.

The download adds the pack origin once to the translation and emits a version 2
`ManualSeed` with the original scan hash and input up-axis. `fuse --initial` refuses a
seed whose up-axis differs from the current scan metadata. Operator-authored version 1
seeds use the frame explicitly declared by the current metadata as described in ADR 0012.
The browser test selects the points with pointer events, validates the exported 90 degree
transform through Python, and checks refusal for both about 0.17 m RMS and an RMS just over
the 0.10 m limit.

# Spatial fidelity benchmark v1

The frozen [corpus](corpus-v1.json) defines four synthetic sites, two manual
alternatives per site and three cameras per alternative at 500 × 400 pixels.
It uses EPSG:2955 / CGVD2013 metres. The development split contains a flat
site and a stepped site. The held-out split has two distinct sites with
different parcels, roof locations, ground steps, wall heights and design
placements. Each site and all its variants stay within one split.

Option A uses two parallel 7 m walls 0.75 m apart, each below the permit height
on its own. The check engine combines their heights. Option B uses one 13 m
wall above the permit threshold. The eye-level view of B intentionally blocks
a ground landmark. The other B cameras see the same ground point. The two
held-out oblique A views have raised-terrace targets and distinct projections.
Coordinates, continuous projected columns and rows, axial depth, first visible
opaque object and integer semantic-mask probe pixels are frozen in the corpus.
The protected keep region has exact local plan bounds. The terrain mask probes
cover measured
ground and inferred ground under the roof. Accepted height probes straddle the
ground steps. Rooflines carry no confirmed height.

## Generate and verify

From the repository root with the locked test environment and GDAL CLI installed:

```sh
out=$(mktemp -d)
uv run python -m tests.spatial_benchmark --output "$out/corpus"
uv run pytest -q tests/test_spatial_benchmark.py
```

Use `--split development` to prepare adapter development inputs, and
`--split held-out` for independent evaluation. The generator calls the
production clip, check and scene compiler on synthetic sources. It writes
`benchmark.json` with the corpus digest, the exact bytes of all authored
inputs and exported assets identified by SHA-256, relative paths, renderer
camera IDs, annotations and hardware/tool versions. Its first-hit labels
cover opaque triangles. Renderers can consume the manifest and independently
evaluate pixel-space object masks and project the protected outline. Renderer
antialiasing, line widths, appearance and device timing are measured in B1/B2.

The verifier measures camera projections, ray occlusion and semantic-mask
probes against the frozen answers. It checks accepted heights, source mask
classes, protected plan bounds, wall dimensions and permit decisions. It
recreates a site in a fresh directory to compare file hashes and verifies that
overlapping draft terraces are rejected without changing accepted inputs.
Generated GeoPackage timestamps and design provenance dates are fixed.

The [geometry fingerprints](geometry-sha256-v1.json) freeze the accepted and
visible meshes across both alternatives. They encode local metres to the
nearest micrometre and compare primitives independently of enumeration or
winding. Binary artifact hashes are intended for repeated runs on the same
toolchain. Exact landmark and mask expectations apply across host environments.

## Local real-terrain holdout

The public bundle contains synthetic cases. The separate real-terrain case was
evaluated locally on openly licensed government elevation data for public parkland
and used hypothetical designs. Its coordinates, rasters and scene assets stay
in the local lot. The case checks model transport. Residential structures,
field accuracy and contractor validation are outside its scope.
See the [A3 evidence record](https://github.com/mepa1363/slopepack/issues/70).

Contains information licensed under the [Open Government Licence – Canada](https://open.canada.ca/en/open-government-licence-canada/)
and the [Open Government Licence – City of Calgary](https://data.calgary.ca/stories/s/u45n-7awa/).
